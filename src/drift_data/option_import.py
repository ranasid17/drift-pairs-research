"""Local immutable import records, addressed by source roles and conventions."""
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
from datetime import UTC, datetime
import json
import sqlite3
import subprocess
import sys

from .option_csv import preview
from .option_example import apply_evidence, examples
from .option_export import open_bundle
from .schemas import ContractError
from .storage.store import canonical, digest

RULES = dict(session_rule="America/New_York", price_basis="raw")
VERSION = 1


def _bundle(data):
    # Bound native Parquet decoding separately from the HTTP worker.
    from .option_export import MAX_BYTES, NAMES
    import struct
    if len(data) > MAX_BYTES or len(data) < 22 or data[-22:-18] != b'PK\x05\x06':
        raise ContractError("Expected a Drift v1 ZIP.")
    count, size, offset, comment = struct.unpack("<HIIH", data[-12:])
    if count != len(NAMES) + 1 or size > 4096 or offset + size + 22 != len(data) or comment:
        raise ContractError("Invalid Drift ZIP directory.")
    return open_bundle(data)


def safe_bundle(data):
    # Only decode in a disposable worker. Return validated tables as JSON.
    try:
        result = subprocess.run([sys.executable, "-m", "drift_data.option_import"],
                                input=data, capture_output=True, timeout=15, check=True)
        from .option_input import _drift
        manifest, tables = json.loads(result.stdout)
        return _drift(manifest["selection"], tables, job=manifest["audit"]["job"], archive=data)
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError):
        raise ContractError("Invalid Drift ZIP or verification time exceeded.") from None


def inspect_files(files):
    if set(files) == {"bundle"}:
        dataset = safe_bundle(files["bundle"])
        rejected, unsupported = [], []
    else:
        result = preview(files["prices"], listings=files.get("listings"), **RULES)
        dataset = result.dataset
        if "evidence" in files:
            dataset = apply_evidence(dataset, json.loads(files["evidence"]))
        rejected = [asdict(r) for r in result.rejected]
        unsupported = list(result.unsupported)
    identity = dict(version=VERSION, files={k: digest(v) for k, v in files.items()}, **RULES)
    days = [str(r.key.session) for r in dataset.rows]
    summary = dict(id=digest(canonical(identity)), identity=identity, source=dataset.source,
                   first=min(days, default=None), last=max(days, default=None),
                   prices=sum(r.bar is not None for r in dataset.rows),
                   listings=sum(r.listing_ref is not None for r in dataset.rows),
                   selected=len(days) if dataset.selection is not None else None,
                   rejected=rejected, unsupported=unsupported)
    if "evidence" in files:
        summary["outcomes"] = [r.request_status for r in dataset.rows]
    return dataset, summary


@contextmanager
def database(root):
    folder = root / "option-imports"
    folder.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(folder / "library.sqlite3", timeout=10)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS imports (
            id TEXT PRIMARY KEY, saved TEXT, summary BLOB, prices BLOB, listings BLOB, bundle BLOB)""")
        db.execute("CREATE TABLE IF NOT EXISTS evidence (id TEXT PRIMARY KEY, data BLOB)")
        with db:
            yield db


def save(root, files, summary):
    if not summary["prices"] and summary["source"] == "csv":
        raise ContractError("Correct the price rows before saving.")
    with database(root) as db:
        _insert(db, files, summary)
    return summary["id"]


def save_examples(root):
    records = [(files, inspect_files(files)[1]) for files in examples()]
    with database(root) as db:
        for files, summary in records:
            _insert(db, files, summary)
    return records[0][1]["id"]


def _insert(db, files, summary):
    db.execute("INSERT INTO imports VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
               (summary["id"], datetime.now(UTC).isoformat(), canonical(summary),
                files.get("prices"), files.get("listings"), files.get("bundle")))
    if "evidence" in files:
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (summary["id"], files["evidence"]))


def catalog(root):
    with database(root) as db:
        for saved, raw in db.execute("SELECT saved,summary FROM imports ORDER BY saved DESC"):
            info = json.loads(raw)
            yield {k: info[k] for k in ("id", "source", "first", "last", "prices")} | {"saved": saved}


def reopen(root, key):
    with database(root) as db:
        evidence = db.execute("SELECT data FROM evidence WHERE id=?", (key,)).fetchone()
        row = db.execute("SELECT saved,summary,prices,listings,bundle FROM imports WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ContractError("Unknown import.")
    files = {k: v for k, v in zip(("prices", "listings", "bundle"), row[2:]) if v is not None}
    if evidence:
        files["evidence"] = evidence[0]
    dataset, info = inspect_files(files)
    if info["id"] != key or canonical(info) != row[1]:
        raise ContractError("Import verification failed.")
    return replace(dataset, imported_at=datetime.fromisoformat(row[0])), info


if __name__ == "__main__":
    from .option_export import MAX_BYTES, open_bundle
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    sys.stdout.buffer.write(canonical(_bundle(data)))
