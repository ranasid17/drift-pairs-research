"""Offline O12 checks for an explicitly selected December 2025 evidence set."""
import argparse
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from drift_data.option_export import export_bundle, open_bundle
from drift_data.option_plan import read_chain
from drift_data.provider.errors import ProviderError
from drift_data.storage.store import Store, StorageError, canonical, digest
from ui.download_store import DownloadError, scheduled_sessions
from ui.library import bars, dataset, DatasetNotFound

SYMBOLS = {"XOM", "XLE"}
EXPIRIES = {"2025-12-05", "2025-12-19"}
START, END = "2025-12-01", "2025-12-12"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_stocks(root, stocks, sessions):
    require(len(stocks) == 2, "underlying_count")
    seen = set()
    for stock in stocks:
        info = dataset(root, stock)
        require(not info["adjusted"] and (info["start"], info["end"]) == (START, END),
                "underlying_scope")
        days = [row["session_date"] for row in bars(root, stock, full=True)["items"]]
        require(days == sessions, "underlying_coverage")
        seen.add(info["ticker"])
    require(seen == SYMBOLS, "underlying_identity")


def check_chains(store, chains, sessions):
    expected = {(symbol, day, expiry) for symbol in SYMBOLS for day in sessions
                for expiry in EXPIRIES if day <= expiry}
    boundary = {(symbol, "2025-12-08", "2025-12-05") for symbol in SYMBOLS}
    observed = set()
    for snapshot in chains:
        selection, contracts = read_chain(store, snapshot)
        key = (selection.underlying, str(selection.session), str(selection.expiry))
        require(key not in observed and key in expected | boundary, "chain_scope")
        require(bool(contracts) == (key in expected), "expiry_boundary")
        observed.add(key)
    require(observed == expected | boundary, "chain_coverage")


def verify(root, stocks, chains, jobs):
    sessions = [str(d) for d in scheduled_sessions(date.fromisoformat(START), date.fromisoformat(END))]
    check_stocks(root, stocks, sessions)
    check_chains(Store(root), chains, sessions)
    rights, tickers, mapped = set(), set(), set()
    observed = set()
    hashes = []
    with TemporaryDirectory() as directory:
        for job in jobs:
            data = export_bundle(root, job)
            require(data == export_bundle(root, job), "export_replay")
            archive = Path(directory) / "relocated.zip"
            archive.write_bytes(data)
            manifest, tables = open_bundle(archive.read_bytes())
            hashes.append(manifest["manifest_hash"])
            plan = manifest["selection"]
            require(set(plan["chains"]) <= set(chains), "unexpected_chain")
            require(manifest["audit"]["capabilities"]["coverage"] == "ready", "incomplete")
            require(not manifest["audit"]["findings"], "unsupported_adjustment")
            contracts = {(c["snapshot_id"], c["contract_id"]): c for c in tables["option_contracts"]}
            for task, outcome in zip(plan["tasks"], tables["option_coverage"], strict=True):
                row = contracts[task["chain"], task["contract_id"]]
                require(task["session"] in sessions, "session_alignment")
                rights.add((row["underlying"], row["expiration"], row["right"]))
                tickers.add(row["ticker"])
                if outcome["status"] == "observed":
                    observed.add(row["underlying"])
            for link in tables["option_adjustments"]:
                before = contracts[link["snapshot_id"], link["before_id"]]
                after = contracts[link["source_ref"].split("/")[0], link["after_id"]]
                require(before["underlying"] == after["underlying"] == "XLE"
                        and before["right"] == after["right"]
                        and before["expiration"] == after["expiration"]
                        and link["memo"] == "OCC 57734" and link["effective_date"] == "2025-12-05"
                        and Decimal(link["strike_divisor"]) == Decimal(link["contract_factor"]) == 2
                        and Decimal(link["premium_multiplier"]) == Decimal(after["shares_per_contract"]) == 100
                        and link["deliverable"] == "100 XLE shares", "split_terms")
                if before["expiration"] == "2025-12-19" and Decimal(before["strike"]) == 90:
                    require(Decimal(after["strike"]) == 45, "split_strike")
                    mapped.add(before["right"])
    require(observed == SYMBOLS, "missing_price_evidence")
    require(0 < len(tickers) <= 48, "sample_size")
    require(rights == {(s, e, r) for s in SYMBOLS for e in EXPIRIES for r in ("call", "put")},
            "sample_coverage")
    require(mapped == {"call", "put"}, "split_sample")
    evidence = {"stocks": sorted(stocks), "chains": sorted(chains), "manifests": sorted(hashes)}
    return {"engineering_checks": "passed", "evidence_id": digest(canonical(evidence)),
            "owner_acceptance": "pending"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--stock", required=True, action="append")
    parser.add_argument("--chain", required=True, action="append")
    parser.add_argument("--job", required=True, action="append")
    args = parser.parse_args()
    try:
        result = verify(args.workspace.resolve(), args.stock, args.chain, args.job)
    except (ValueError, TypeError, KeyError, OSError, ArithmeticError, StorageError,
            sqlite3.Error, DownloadError, DatasetNotFound, ProviderError):
        print(json.dumps({"engineering_checks": "failed", "owner_acceptance": "pending"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
