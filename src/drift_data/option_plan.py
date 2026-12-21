"""Offline selection of contract days from verified historical chain snapshots."""
import json
from datetime import date
from decimal import Decimal

from .acquisition.plan import identifier
from .options import Selection, reconstruct
from .provider.doctor import atomic
from .schemas import ContractError
from .storage.store import Store, canonical, digest

MAX_CONTRACTS = 48
MAX_REQUESTS = 480


def read_chain(store, snapshot):
    pages = store.read_snapshot(identifier(snapshot, 32))
    partition, = pages
    prefix, symbol, session, expiry, kind = partition.split("_")
    if prefix != "options-v1" or kind != "chain":
        raise ContractError("Expected a dated chain.")
    selection = Selection(symbol.replace("-dot-", "."), date.fromisoformat(session), None if expiry == "all" else date.fromisoformat(expiry))
    if selection.partition != partition:
        raise ContractError("Chain selection mismatch.")
    return selection, reconstruct(selection, snapshot, pages[partition])["option_contracts"]


def build(store, chains, *, right="both", strike_min=None, strike_max=None,
          expiry_min=None, expiry_max=None, tickers=(), expiries=None):
    if not 1 <= len(chains) <= 64 or right not in ("both", "call", "put"):
        raise ContractError("Invalid chain selection.")
    low = Decimal(strike_min) if strike_min is not None else Decimal(0)
    high = Decimal(strike_max) if strike_max is not None else Decimal("1e16")
    if not low.is_finite() or not high.is_finite() or not 0 <= low <= high:
        raise ContractError("Minimum strike must be a finite nonnegative number no greater than the maximum strike.")
    start = date.fromisoformat(expiry_min) if expiry_min else date.min
    end = date.fromisoformat(expiry_max) if expiry_max else date.max
    dates = set()
    if expiries is not None:
        if not isinstance(expiries, list) or not 1 <= len(expiries) <= 2:
            raise ContractError("Choose one or two expirations.")
        dates = {date.fromisoformat(value) for value in expiries}
        if len(dates) != len(expiries):
            raise ContractError("Choose distinct expirations.")
    pairs = 0
    seen = set()
    selected = set()
    tasks = []
    for snapshot in sorted(chains):
        selection, contracts = read_chain(store, snapshot)
        if selection in seen:
            raise ContractError("Choose one revision per chain.")
        seen.add(selection)
        if (selection.expiry is None) != bool(dates):
            raise ContractError("Select expirations for historical listings.")
        pairs += sum(selection.session <= expiry for expiry in dates)
        if pairs > 64:
            raise ContractError("Shorten the range to 64 session and expiration pairs or fewer.")
        for row in contracts:
            expiry = date.fromisoformat(row["expiration"])
            if not start <= expiry <= end or (dates and expiry not in dates):
                continue
            ticker = row["ticker"]
            if tickers and ticker not in tickers:
                continue
            if right != "both" and right != row["right"]:
                continue
            if not low <= Decimal(row["strike"]) <= high:
                continue
            selected.add(ticker)
            tasks.append({"chain": snapshot, "symbol": selection.underlying,
                          "session": str(selection.session), "expiry": row["expiration"],
                          "ticker": ticker, "contract_id": row["contract_id"]})
    if not tasks or set(tickers) - selected:
        raise ContractError("No listed contracts match these dates, expiration and strike filters. Check the expiration date or widen the strike range.")
    if dates and {task["expiry"] for task in tasks} != set(expiries):
        raise ContractError("An expiration has no matches. Widen the strikes, change sides or remove it.")
    if len(selected) > MAX_CONTRACTS or len(tasks) > MAX_REQUESTS:
        raise ContractError(f"The selection matches {len(selected)} contracts and {len(tasks)} contract days. Narrow the strike range, choose calls or puts, or shorten the date range to stay within 48 contracts and 480 contract days.")
    filters = dict(right=right, strike_min=strike_min, strike_max=strike_max,
                   expiry_min=expiry_min, expiry_max=expiry_max, tickers=sorted(set(tickers)))
    if dates:
        filters["expiries"] = sorted(expiries)
    return {"version": 1, "chains": sorted(chains), "filters": filters,
            "tasks": sorted(tasks, key=lambda t: (t["session"], t["ticker"]))}


def save_plan(root, chains, **filters):
    plan = build(Store(root), chains, **filters)
    key = digest(canonical(plan))
    atomic(root / "options" / "plans" / key, canonical(plan))
    count = len(plan["tasks"])
    return {"plan": key, "contracts": len({t["ticker"] for t in plan["tasks"]}),
            "requests": count, "attempt_cap": 2 * count,
            "minimum_spacing_seconds": 12 * (count - 1), "estimated_bytes": 32768 * count,
            "assumptions": "One request per listed contract day, five per minute, 32 KiB per snapshot. "
                           "Excludes retries, initial wait and network latency.",
            "tasks": plan["tasks"]}


def load_plan(store, key):
    plan = json.loads((store.root / "options" / "plans" / identifier(key)).read_bytes())
    if digest(canonical(plan)) != key or build(store, plan["chains"], **plan["filters"]) != plan:
        raise ContractError("Plan verification failed.")
    return plan


def selection_for(task):
    return Selection(task["symbol"], date.fromisoformat(task["session"]),
                     date.fromisoformat(task["expiry"]), task["ticker"])
