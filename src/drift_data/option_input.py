"""Immutable daily options evidence. None means unknown, including for coverage."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from .option_export import job_tables, open_bundle
from .option_plan import selection_for
from .schemas import ContractError
from .storage.store import canonical, digest


@dataclass(frozen=True)
class ContractDay:
    underlying: str
    session: date
    expiration: date
    right: str
    strike: Decimal
    contract_id: str | None = None


@dataclass(frozen=True)
class Bar:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source_ref: str
    snapshot: str | None = None
    published_at: datetime | None = None


@dataclass(frozen=True)
class Evidence:
    key: ContractDay
    bar: Bar | None
    listing_ref: str | None = None
    request_status: str | None = None
    request_ref: str | None = None
    retrieved_at: str | None = None
    body_hash: str | None = None
    attempt_status: str | None = None


@dataclass(frozen=True)
class AuditInput:
    source: str
    source_id: str
    schema_version: int
    rows: tuple[Evidence, ...]
    session_rule: str | None
    price_basis: str | None
    imported_at: datetime | None = None
    file_hashes: tuple[tuple[str, str], ...] = ()
    # Canonical JSON retains the original filters, deliverables and split links.
    selection: bytes | None = None
    contracts: bytes | None = None
    adjustments: bytes | None = None
    job_status: str | None = None
    findings: bytes | None = None
    price_kind: str = "trade"
    adjustment_status: str | None = None


def from_file_rows(data, rows, *, session_rule=None, price_basis=None, imported_at=None,
                   listings=None):
    """Adapt validated CSV records. A listing is never evidence of a request."""
    hashes = (("prices", digest(data)),)
    if listings is not None:
        hashes += (("listings", digest(listings)),)
    return AuditInput("csv", digest(canonical(hashes)), 1, tuple(rows), session_rule,
                      price_basis, imported_at, hashes)


def _drift(plan, tables, *, audit, receipts=None, state=None, archive=None, imported_at=None):
    terms = {(r["snapshot_id"], r["contract_id"]): r for r in tables["option_contracts"]}
    prices = {(r["session"], r["contract_id"]): r for r in tables["option_daily_bars"]}
    rows = []
    for i, (task, outcome) in enumerate(zip(plan["tasks"], tables["option_coverage"], strict=True)):
        term = terms[task["chain"], task["contract_id"]]
        if (term["underlying"], term["expiration"], term["ticker"]) != (
                task["symbol"], task["expiry"], task["ticker"]):
            raise ContractError("Selection disagrees with contract terms.")
        day = ContractDay(term["underlying"], date.fromisoformat(task["session"]),
                          date.fromisoformat(term["expiration"]), term["right"],
                          Decimal(term["strike"]), task["contract_id"])
        raw = prices.get((task["session"], task["contract_id"]))
        bar = None
        if raw is not None:
            bar = Bar(*(Decimal(raw[k]) for k in ("open", "high", "low", "close")),
                      raw["volume_contracts"], raw["source_ref"], raw["snapshot_id"])
        snapshot = outcome["snapshot_id"]
        receipt = {}
        if receipts is not None and outcome["status"] in ("observed", "no_bar_returned"):
            receipt, = receipts[snapshot, selection_for(task).partition]
        attempt = state["results"][i] if state is not None else None
        rows.append(Evidence(day, bar, task["chain"] + "/" + term["source_ref"],
                             outcome["status"], snapshot + "/" + outcome["source_ref"],
                             receipt.get("retrieved_at"), receipt.get("body_hash"),
                             attempt["status"] if attempt else None))
    # v1 Parquet uses a fixed scale even for integer split factors.
    links = []
    for row in tables["option_adjustments"]:
        link = dict(row)
        for field in ("strike_divisor", "contract_factor", "premium_multiplier"):
            link[field] = format(Decimal(row[field]), ".12f")
        links.append(link)
    return AuditInput("bundle" if archive is not None else "job", audit["job"], 1, tuple(rows),
                      "America/New_York", "raw", imported_at,
                      (("bundle", digest(archive)),) if archive is not None else (),
                      canonical(plan), canonical(tables["option_contracts"]),
                      canonical(links), state["status"] if state else "complete", canonical(audit.get("findings") or []),
                      adjustment_status=audit.get("capabilities", {}).get("adjustments"))


def from_job(root, job):
    receipts = {}
    plan, state, report, tables = job_tables(root, job, receipts=receipts)
    return _drift(plan, tables, audit=report, receipts=receipts, state=state)


def from_bundle(data, *, imported_at=None):
    manifest, tables = open_bundle(data)
    return _drift(manifest["selection"], tables, audit=manifest["audit"],
                  archive=data, imported_at=imported_at)
