"""Rebuild daily facts and independent quality verdicts from local evidence."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from .acquisition.fetch import read_state
from .option_download import SUCCESS, read_job, verified_body
from .option_plan import read_chain, selection_for
from .option_tables import validate_table
from .options import validate_probe
from .provider.sanitize import RawNumber, decode
from .schemas import ContractError
from .storage.store import Store, canonical, digest

BEFORE = "2025-12-04"
EFFECTIVE = "2025-12-05"


def standard(row):
    return (row["ticker"].startswith("O:" + row["underlying"] + row["expiration"][2:].replace("-", ""))
            and Decimal(row["shares_per_contract"] or "0") == 100 and not row["additional_underlyings"])


def split_key(row, *, before=False):
    strike = Decimal(row["strike"])
    if before:
        strike = (strike / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return row["expiration"], row["right"], strike


def reconcile(store, plan):
    # Inspect both full chains to catch collisions even outside the price filter.
    source, target = [], []
    selected = {(t["session"], t["contract_id"]) for t in plan["tasks"]}
    flags = []
    for snapshot in plan["chains"]:
        selection, contracts = read_chain(store, snapshot)
        day = str(selection.session)
        for row in contracts:
            if not standard(row):
                if (day, row["contract_id"]) in selected:
                    flags.append(["unsupported_terms", day, row["ticker"]])
                continue
            if selection.underlying == "XLE" and row["expiration"] >= EFFECTIVE:
                if day == BEFORE:
                    source.append(row)
                if day == EFFECTIVE:
                    target.append(row)
    expiries = {}
    for task in plan["tasks"]:
        if task["symbol"] == "XLE" and task["expiry"] >= EFFECTIVE:
            expiries.setdefault(task["expiry"], set()).add(task["session"])
    crossing = {expiry for expiry, days in expiries.items() if min(days) < EFFECTIVE <= max(days)}
    if not crossing:
        return [], flags, "blocked" if flags else "not_applicable"
    counts = Counter(split_key(row, before=True) for row in source)
    after = {split_key(row): row for row in target}
    links = []
    for old in source:
        key = split_key(old, before=True)
        new = after.get(key)
        if old["expiration"] not in crossing or (BEFORE, old["contract_id"]) not in selected:
            continue
        if counts[key] != 1 or not new or old["exercise_style"] != new["exercise_style"]:
            flags.append(["ambiguous_or_missing", BEFORE, old["ticker"]])
            continue
        links.append({"schema_version": 1, "snapshot_id": old["snapshot_id"],
                      "source_ref": new["snapshot_id"] + "/" + new["source_ref"],
                      "effective_date": EFFECTIVE, "before_id": old["contract_id"],
                      "after_id": new["contract_id"], "strike_divisor": "2",
                      "contract_factor": "2", "premium_multiplier": "100",
                      "deliverable": "100 XLE shares", "memo": "OCC 57734"})
    mapped = {link["before_id"] for link in links}
    for expiry in sorted(crossing):
        if not any(row["expiration"] == expiry and row["contract_id"] in mapped for row in source):
            flags.append(["missing_split_evidence", EFFECTIVE, expiry])
    return links, flags, "blocked" if flags else "ready"


def integer(value):
    if not isinstance(value, RawNumber) or not value.isdigit():
        raise ContractError("Invalid count.")
    return int(value)


def daily_bar(task, result, body):
    payload = decode(body)
    rows = payload.get("results") or []
    if not rows:
        return None
    row = rows[0]
    selection = selection_for(task)
    validate_probe(selection, row)
    if "vw" in row and (not isinstance(row["vw"], RawNumber) or Decimal(row["vw"]) <= 0):
        raise ContractError("Invalid VWAP.")
    return {"schema_version": 1, "snapshot_id": result["snapshot"],
            "source_ref": selection.partition + "/1/results/0",
            "session": task["session"], "contract_id": task["contract_id"],
            "timestamp_ms": integer(row["t"]), "adjusted": False,
            "open": row["o"], "high": row["h"], "low": row["l"], "close": row["c"],
            "volume_contracts": integer(row["v"]), "vwap": row.get("vw"),
            "trade_count": integer(row["n"]) if "n" in row else None}


def alignment(config, acquisition, tasks):
    if not acquisition:
        return "unverified"
    plan, state = read_state(config, acquisition)
    available = set()
    for task in plan["tasks"]:
        part = state["partitions"][task["id"]]
        if task["endpoint"] == "day" and part["status"] == "complete":
            for session in task["sessions"]:
                if session["date"] not in part["diagnostic"]["missing"]:
                    available.add((task["symbol"], session["date"]))
    return "ready" if all((t["symbol"], t["session"]) in available for t in tasks) else "blocked"


def audit(config, job, *, acquisition=None, receipts=None):
    store = Store(config.data_root)
    plan, state = read_job(store, job)
    bars, coverage = [], []
    for task, result in zip(plan["tasks"], state["results"], strict=True):
        status = "incomplete"
        if result and result["status"] in SUCCESS:
            bar = daily_bar(task, result, verified_body(store, task, result, receipts=receipts))
            if bar:
                bars.append(bar)
            status = "observed" if bar else "no_bar_returned"
        elif result and result["status"] == "entitlement_denied":
            status = "not_entitled"
        coverage.append({"schema_version": 1, "session": task["session"], "ticker": task["ticker"],
                         "snapshot_id": result["snapshot"] if result else task["chain"],
                         "source_ref": selection_for(task).partition if result else task["contract_id"],
                         "status": status})
    links, flags, adjustments = reconcile(store, plan)
    tables = {"option_daily_bars": bars, "option_coverage": coverage, "option_adjustments": links}
    for name, rows in tables.items():
        validate_table(name, rows)
    complete = all(row["status"] in ("observed", "no_bar_returned") for row in coverage)
    capabilities = {"discovery": "ready", "coverage": "ready" if complete else "blocked",
                    "pricing": "ready" if len(bars) == len(coverage) else "partial" if bars else "blocked",
                    "adjustments": adjustments,
                    "underlying_alignment": alignment(config, acquisition, plan["tasks"])}
    report = {"version": 1, "job": job, "plan": state["plan"], "acquisition": acquisition,
              "capabilities": capabilities, "findings": flags, **tables}
    return {**report, "audit_hash": digest(canonical(report))}
