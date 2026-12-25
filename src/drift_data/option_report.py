"""Private comparison reports and a portable, data-free replay recipe."""
from decimal import Decimal
from html import escape
from importlib.metadata import version
import json

from .option_compare import FIELDS, load_saved, saved_comparison
from .option_export import export_bundle
from .schemas import ContractError
from .storage.store import canonical, digest


def comparison_view(root, baseline, candidate, *, jobs=None):
    report = saved_comparison(root, baseline, candidate, jobs=jobs)
    report["datasets"] = [baseline, candidate]
    report["revision"] = digest(canonical(report))
    return report


def result_hash(report):
    # Parquet stores a fixed scale. Ignore display precision and workspace IDs.
    rows = []
    for row in report["rows"]:
        bars = [{key: format(Decimal(value).normalize(), "f") for key, value in bar.items()}
                if bar else None for bar in row["bars"]]
        rows.append(dict(row, bars=bars))
    values = {key: report[key] for key in ("counts", "totals", "overlap", "metadata", "rejections")}
    return digest(canonical(dict(values, rows=rows)))


def _input(root, key, jobs):
    saved = load_saved(root, key, jobs=jobs)
    if saved.data.source == "job":
        # A completed job travels as the same verified ZIP offered in Saved data.
        hashes = {"bundle": digest(export_bundle(jobs or root, key))}
    else:
        hashes = saved.info["identity"]["files"]
    return {"files": hashes, "selection_sha256": digest(saved.data.selection or b"")}


def recipe(root, report, *, jobs=None):
    # Pin eligibility to the snapshot, even if a paused download finishes later.
    for key, state in zip(report["datasets"], report["job_states"], strict=True):
        if len(key) == 32 and state != "complete":
            raise ContractError("Finish the job and check overlap again before saving a recipe.")
    baseline, candidate = report["datasets"]
    return {
        "format": "openmarketkit-comparison-v1",
        "rules": {"comparison": 1, "schema": 1, "calendar": "XNYS",
                  "calendar_version": version("exchange-calendars"),
                  "session": "America/New_York", "price": "raw-trade", "tolerance": "0"},
        "inputs": {"baseline": _input(root, baseline, jobs), "candidate": _input(root, candidate, jobs)},
        "result_sha256": result_hash(report),
    }


def _bar(bar):
    if bar is None:
        return "—"
    return " / ".join(bar[field] for field in FIELDS)


def html_report(report):
    def pair(values):
        return " → ".join(str(value) if value is not None else "—" for value in values)

    parts = ["""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>OpenMarketKit · Daily options comparison</title>
<style>
body{font:1rem/1.5 system-ui;color:#132f45;max-width:80rem;margin:auto;padding:1rem;overflow-wrap:anywhere}
h1,h2,a{color:#134972} table{font-size:.9rem;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:.55rem;text-align:left;vertical-align:top;border-bottom:1px solid #81aecf}
thead{background:#e4f1fb}section{overflow:auto}caption{text-align:left;padding-block:1rem}
:focus-visible{outline:3px solid #2480c6;outline-offset:3px}
@media screen{table{width:100%;min-width:60rem;table-layout:fixed}
caption{position:sticky;left:0;max-width:calc(100vw - 2rem)}
tbody tr:hover{background:#f0f5f9}}
@media print{@page{size:landscape;margin:12mm}body{padding:0}table{font-size:9pt;width:100%;table-layout:fixed}
section{overflow:visible}th,td{padding:4pt}tr{break-inside:avoid}a{display:none}}
</style><body><main><h1>Daily options comparison</h1>
<p>Private · OpenMarketKit · Baseline → candidate</p>"""]
    parts.append(f'<p>{report["overlap"]} shared contract-days · {escape(pair(report["totals"]))} total'
                 f' · {escape(pair(report["rejections"]))} excluded source rows</p>')
    parts.append("<p>" + " · ".join(f"{escape(k)} {v}" for k, v in report["counts"].items()) + "</p>")
    parts.append("""<a href="#inputs">Inputs and conventions</a>
<section tabindex="0" aria-label="Daily results"><table>
<caption>Open / high / low / close in USD per share / volume in contracts.
A dash indicates an absent or withheld value. Listing evidence is present or unknown.</caption>
<thead><tr>""")
    for heading in ("Session and contract", "Finding", "Baseline", "Candidate", "Request", "Listing", "Source"):
        parts.append(f'<th scope="col">{heading}</th>')
    parts.append("</tr></thead><tbody>")
    for row in report["rows"]:
        key = " · ".join(row[field] for field in ("session", "symbol", "strike", "side", "expiry"))
        parts.append(f'<tr><th scope="row">{escape(key)}</th>')
        for value in (" · ".join(filter(None, (row["status"], row["reason"]))),
                      *map(_bar, row["bars"]), pair(row["coverage"]),
                      pair(["Present" if item else "Unknown" for item in row["listing"]]),
                      pair(row["sources"])):
            parts.append(f"<td>{escape(value)}</td>")
        parts.append("</tr>")
    parts.append('</tbody></table></section><h2 id="inputs">Inputs and conventions</h2><dl>')
    for field, values in {"datasets": report["datasets"], **report["metadata"]}.items():
        text = " → ".join(json.dumps(value, ensure_ascii=False) for value in values)
        parts.append(f"<dt>{escape(field.replace('_', ' '))}</dt><dd>{escape(text)}</dd>")
    parts.append("</dl></main></body></html>")
    return "".join(parts)


class ReplayError(ContractError):
    """Fixed messages suitable for display without echoing file content."""


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ReplayError("Duplicate recipe fields.")
    return result


def replay(root, baseline, candidate, text, *, jobs=None):
    """Rebuild from user-selected local IDs only. Recipes never specify paths."""
    if not isinstance(text, str) or len(text) > 4096:
        raise ReplayError("Choose a comparison recipe up to 4 KiB.")
    try:
        expected = json.loads(text, object_pairs_hook=_unique_fields)
        if not isinstance(expected, dict) or len(text.encode("utf-8")) > 4096:
            raise ValueError()
        canonical(expected)
    except (ValueError, RecursionError):
        raise ReplayError("Invalid comparison recipe. Select the original recipe JSON.") from None

    report = comparison_view(root, baseline, candidate, jobs=jobs)
    actual = recipe(root, report, jobs=jobs)
    if expected.keys() != actual.keys() or expected["format"] != actual["format"]:
        raise ReplayError("Unsupported recipe format. Check the original export.")
    if canonical(expected["rules"]) != canonical(actual["rules"]):
        raise ReplayError("Rules, schema or calendar differ. Use the original software environment.")
    if canonical(expected["inputs"]) != canonical(actual["inputs"]):
        raise ReplayError("Input or selection changed. Check file versions and baseline order.")
    if expected["result_sha256"] != actual["result_sha256"]:
        raise ReplayError("The comparison differs from the recorded findings.")
    return report
