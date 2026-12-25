"""Exact comparison of two verified daily option selections."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
import json
import re

from .option_audit import standard
from .option_example import SYNTHETIC_TERMS
from .option_health import outcome
from .option_import import reopen
from .option_input import AuditInput, from_job
from .schemas import ContractError

FIELDS = ("open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class SavedInput:
    data: AuditInput
    info: dict


def load_saved(root, key, *, jobs=None):
    if isinstance(key, str) and re.fullmatch("[a-f0-9]{32}", key):
        return SavedInput(from_job(jobs or root, key), {})
    if isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key):
        return SavedInput(*reopen(root, key))
    raise ContractError("Invalid saved dataset ID.")


def _index(dataset):
    groups = defaultdict(list)
    for row in dataset.rows:
        day = row.key
        groups[day.underlying, day.session, day.expiration, day.right, day.strike].append(row)
    return groups


def _contracts(dataset):
    terms = {}
    for term in json.loads(dataset.contracts or b"[]"):
        # A contract may have been listed on more than one date.
        terms[term["snapshot_id"], term["contract_id"]] = term
    return terms


def _terms(dataset, terms, row):
    day = row.key
    if dataset.source in ("Synthetic A", "Synthetic B"):
        # Only the built-in, versioned example declares this fictional deliverable.
        return SYNTHETIC_TERMS if day.underlying == "TEST" else None
    if not day.contract_id or not row.listing_ref:
        return None
    term = terms.get((row.listing_ref.split("/", 1)[0], day.contract_id))
    if not term or not standard(term) or not term["exercise_style"]:
        return None
    return (term["ticker"], Decimal(term["shares_per_contract"]), term["exercise_style"],
            term["correction"])


def _values(row):
    if row is None or row.bar is None:
        return None
    return {field: str(getattr(row.bar, field)) for field in FIELDS}


def _difference(left, right, left_terms, right_terms, compatible, blocked):
    if len(left) > 1 or len(right) > 1:
        return "Ambiguous", "Multiple records for the same contract-day"
    if not left or not right:
        return "Outside overlap", "Only in " + ("baseline" if left else "candidate")
    if blocked:
        return "Unresolved", "Adjustment audit blocked or missing. Check Data Health."
    if not compatible:
        return "Incompatible", "Session, price convention, schema or adjustment differs"
    if left_terms is None or right_terms is None:
        return "Unresolved", "Missing or unsupported contract terms"
    if left_terms != right_terms:
        return "Incompatible", "Contract terms differ"
    a, b = left[0].bar, right[0].bar
    if not a and not b:
        return "Unpriced", "Neither has a bar"
    if not a or not b:
        return ("Added" if b else "Removed"), "Price bar"
    changed = [name for name in FIELDS if getattr(a, name) != getattr(b, name)]
    return ("Revised", ", ".join(changed)) if changed else ("Unchanged", "")


def compare(a, b):
    """Keep membership, listing, request and price differences independent."""
    left, right = _index(a), _index(b)
    terms_a, terms_b = _contracts(a), _contracts(b)
    filters = [json.loads(d.selection or b"{}").get("filters") for d in (a, b)]
    metadata = {field: [getattr(a, field), getattr(b, field)]
                for field in ("session_rule", "price_basis", "schema_version", "price_kind", "adjustment_status")}
    metadata["filters"] = filters
    # The archive records snapshot-specific references alongside the economic terms.
    def adjustment_terms(dataset):
        fields = ("before_id", "after_id", "effective_date", "strike_divisor",
                  "contract_factor", "premium_multiplier", "deliverable", "memo")
        return sorted(tuple(link.get(k, "") for k in fields)
                      for link in json.loads(dataset.adjustments or b"[]"))

    metadata["adjustments"] = [adjustment_terms(a), adjustment_terms(b)]
    # A split collision can leave both link lists empty despite a blocked audit.
    blocked = any(d.source in ("job", "bundle") and
                  (d.adjustment_status not in ("ready", "not_applicable") or json.loads(d.findings or b"[]"))
                  for d in (a, b))
    compatible = (a.session_rule == b.session_rule == "America/New_York"
                  and a.price_basis == b.price_basis == "raw"
                  and a.price_kind == b.price_kind == "trade"
                  and a.schema_version == b.schema_version == 1
                  and metadata["adjustments"][0] == metadata["adjustments"][1])
    counts = Counter()
    rows = []
    for key in sorted(left.keys() | right.keys()):
        x, y = left.get(key, []), right.get(key, [])
        before = x[0] if len(x) == 1 else None
        after = y[0] if len(y) == 1 else None
        status, reason = _difference(x, y, _terms(a, terms_a, before) if before else None,
                                     _terms(b, terms_b, after) if after else None, compatible, blocked)
        counts[status] += 1
        listing = [bool(r.listing_ref) if r else None for r in (before, after)]
        coverage = [outcome(r) if r else None for r in (before, after)]
        if before and after:
            counts["Listing changes"] += listing[0] != listing[1]
            counts["Coverage changes"] += coverage[0] != coverage[1]
        symbol, session, expiry, side, strike = key
        bars = [_values(before), _values(after)]
        if status in ("Unresolved", "Incompatible", "Ambiguous"):
            bars = [None, None]
        rows.append(dict(symbol=symbol, session=str(session), expiry=str(expiry),
                         side=side, strike=str(strike), status=status, reason=reason,
                         listing=listing, coverage=coverage,
                         bars=bars,
                         sources=[(r.bar.source_ref if r.bar else r.listing_ref) if r else None
                                  for r in (before, after)]))
    return dict(overlap=len(left.keys() & right.keys()), totals=[len(left), len(right)],
                metadata=metadata, counts=dict(counts), rows=rows)


def saved_comparison(root, baseline, candidate, *, jobs=None):
    pair = [load_saved(root, key, jobs=jobs) for key in (baseline, candidate)]
    result = compare(*(item.data for item in pair))
    result["job_states"] = [item.data.job_status if item.data.source == "job" else None
                            for item in pair]
    result["rejections"] = [len(item.info.get("rejected", [])) for item in pair]
    return result
