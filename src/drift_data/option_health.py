"""Explain daily option evidence without inferring requests from listings."""
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date
from functools import lru_cache
import json

from .option_audit import standard


@lru_cache(maxsize=1)
def sessions():
    import exchange_calendars
    calendar = exchange_calendars.get_calendar("XNYS", start="2003-09-10", end=f"{date.today().year+1}-12-31")
    return frozenset(day.date() for day in calendar.sessions)


def outcome(row):
    if row.request_status == "incomplete":
        if row.attempt_status:
            return "failed"
        # Legacy jobs do not persist an in-flight marker. A blank result may
        # have been interrupted before the response was written.
        return "incomplete"
    return {"no_bar_returned": "empty", "not_entitled": "denied"}.get(
        row.request_status, row.request_status or "unknown")


def validate(row, calendar, bounds):
    day, bar = row.key, row.bar
    if not day.strike.is_finite() or day.strike <= 0:
        yield "Invalid strike"
    if day.session > day.expiration:
        yield "Session after expiry"
    if not calendar or not bounds[0] <= day.session <= bounds[1]:
        yield "Session check unavailable"
    elif day.session not in calendar:
        yield "Outside XNYS trading sessions"
    if bar:
        prices = (bar.open, bar.high, bar.low, bar.close)
        if not all(x.is_finite() for x in prices):
            yield "Nonfinite price"
        elif min(prices) < 0 or bar.low != min(prices) or bar.high != max(prices):
            yield "Invalid OHLC range"
        if bar.volume < 0:
            yield "Negative volume"
        elif bar.volume == 0:
            yield "Zero reported volume"


def health(dataset, rejected=()):
    calendar = sessions() if dataset.session_rule == "America/New_York" else None
    bounds = (min(calendar), max(calendar)) if calendar else None
    terms = {t["contract_id"]: t for t in json.loads(dataset.contracts or b"[]")}
    links = json.loads(dataset.adjustments or b"[]")
    adjustments = defaultdict(list)
    for link in links:
        for field in ("before_id", "after_id"):
            adjustments[link[field]].append(link["memo"])
    selection = json.loads(dataset.selection or b"{}")
    tasks = selection.get("tasks", [])
    selected = {(t["session"], t["contract_id"]) for t in tasks}
    counts = Counter()
    rows = []
    seen = defaultdict(list)
    for row in dataset.rows:
        day, bar = row.key, row.bar
        state = outcome(row)
        issues = list(validate(row, calendar, bounds))
        if tasks and (str(day.session), day.contract_id) not in selected:
            issues.append("Outside selection")
            state = "excluded"
        term = terms.get(day.contract_id)
        if term and not standard(term):
            issues.append("Unsupported deliverable")
        if state != "excluded":
            counts[state] += 1
        record = dict(underlying=day.underlying, session=str(day.session), expiry=str(day.expiration),
                      side=day.right, strike=str(day.strike), outcome=state, issues=issues,
                      listing=row.listing_ref, request=row.request_ref, attempt=row.attempt_status,
                      retrieved=row.retrieved_at, bar=asdict(bar) if bar else None,
                      adjustments=adjustments.get(day.contract_id, []), contract=day.contract_id)
        rows.append(record)
        seen[day.underlying, day.session, day.expiration, day.right, day.strike].append(record)
    for group in seen.values():
        if len(group) > 1:
            problem = "Conflicting contract terms" if len({r["contract"] for r in group}) > 1 else "Duplicate contract-day"
            for record in group:
                record["issues"].append(problem)
    total = len(tasks) if tasks else len(selection["selected"]) if "selected" in selection else None
    result = dict(source=dataset.source, selected=total, outcomes=dict(counts),
                  successful=counts["observed"] + counts["empty"] if total is not None else None,
                  prices=sum(r["bar"] is not None and r["outcome"] != "excluded" for r in rows),
                  listings=sum(bool(r["listing"]) for r in rows), discovery="Full listing scope unknown",
                  underlying="Synchronized underlying prices unavailable",
                  adjustments=links, rows=rows, rejected=list(rejected),
                  findings=json.loads(dataset.findings or b"[]"))
    return json.loads(json.dumps(result, default=str))


def saved_health(root, key):
    """Resolve a local daily job or an immutable import by its full ID."""
    import re
    from .option_input import from_job
    if re.fullmatch("[a-f0-9]{32}", key):
        return health(from_job(root, key))
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid dataset ID")
    try:
        from .option_import import reopen
    except ImportError:
        raise ValueError("Import support unavailable") from None
    dataset, info = reopen(root, key)
    return health(dataset, info["rejected"])
