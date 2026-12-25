"""Bounded, read-only preview for daily trade prices and optional dated listings."""
import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO, TextIOWrapper
import re
from time import monotonic

from .option_input import AuditInput, Bar, ContractDay, Evidence, from_file_rows
from .option_tables import TERMS
from .schemas import ContractError, FORMATS

KEY = ("underlying", "session", "expiration", "right", "strike")
PRICES = (*KEY, "open", "high", "low", "close", "volume")
MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 100_000
MAX_SECONDS = 5
MAX_RECORD = 16_384


@dataclass(frozen=True)
class Rejection:
    source_ref: str
    reason: str


@dataclass(frozen=True)
class Preview:
    dataset: AuditInput
    rejected: tuple[Rejection, ...]
    unsupported: tuple[tuple[str, str], ...]
    first_session: date | None
    last_session: date | None
    price_count: int
    listing_count: int


def _day(row):
    if not re.fullmatch(TERMS["underlying"]["pattern"], row["underlying"]):
        raise ContractError("Expected an uppercase underlying symbol.")
    if row["right"] not in ("call", "put"):
        raise ContractError("Expected call or put.")
    for field in ("session", "expiration"):
        if not FORMATS.conforms(row[field], "date"):
            raise ContractError(f"Expected YYYY-MM-DD for {field}.")
    return ContractDay(row["underlying"], date.fromisoformat(row["session"]),
                       date.fromisoformat(row["expiration"]), row["right"],
                       _decimal(row, "strike"))


def _decimal(row, field):
    if not FORMATS.conforms(row[field], "decimal28-12") or not row[field].isascii():
        raise ContractError(f"Expected a decimal with up to 12 fractional digits for {field}.")
    return Decimal(row[field])


def _bar(row, ref):
    if not re.fullmatch(r"[0-9]{1,19}", row["volume"]) or int(row["volume"]) >= 2**63:
        raise ContractError("Expected nonnegative integer contract volume.")
    return Bar(*(_decimal(row, field) for field in PRICES[5:9]), int(row["volume"]), ref)


def preview(prices: bytes, *, listings: bytes | None = None, session_rule: str,
            price_basis: str, cancelled=lambda: False) -> Preview:
    """Callers must bound uploads before buffering. No files are created here."""
    if session_rule != "America/New_York" or price_basis != "raw":
        raise ContractError("Confirm raw option trades and America/New_York sessions.")
    if len(prices) + (len(listings) if listings is not None else 0) > MAX_BYTES:
        raise ContractError("CSV files exceed the combined byte limit.")
    deadline = monotonic() + MAX_SECONDS
    rejected, unsupported = [], []
    count = 0

    def check():
        if cancelled():
            raise ContractError("CSV preview cancelled.")
        if monotonic() >= deadline:
            raise ContractError("CSV preview timed out.")

    def parse(data, source, required):
        nonlocal count
        check()
        accepted, duplicates = {}, set()
        with TextIOWrapper(BytesIO(data), encoding="utf-8-sig", newline="") as stream:
            # Limit a logical record before csv.reader allocates its field list.
            remaining = MAX_RECORD

            def lines():
                nonlocal remaining
                while True:
                    check()
                    line = stream.readline(remaining + 1)
                    if not line:
                        return
                    remaining -= len(line)
                    if remaining < 0:
                        raise ContractError("CSV record too long.")
                    yield line

            reader = csv.reader(lines(), strict=True)
            header = next(reader, [])
            if (len(header) > 64 or len(set(header)) != len(header)
                    or not set(required).issubset(header)
                    or any(not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,63}", name) for name in header)):
                raise ContractError(f"Invalid {source} header. Required columns: {', '.join(required)}.")
            unsupported.extend((source, name) for name in header if name not in required)
            while True:
                remaining = MAX_RECORD
                ref = f"{source}:{reader.line_num + 1}"
                fields = next(reader, None)
                if fields is None:
                    break
                count += 1
                if count > MAX_ROWS:
                    raise ContractError("Combined CSV row limit exceeded.")
                if len(fields) != len(header):
                    rejected.append(Rejection(ref, "Wrong column count."))
                    continue
                row = dict(zip(header, fields, strict=True))
                try:
                    day = _day(row)
                    bar = _bar(row, ref) if source == "prices" else None
                except ContractError as error:
                    rejected.append(Rejection(ref, str(error)))
                    continue
                # Ambiguous duplicates have no winner, even when spelled differently.
                if day in accepted or day in duplicates:
                    reason = "Duplicate contract day."
                    if day in accepted:
                        rejected.append(Rejection(accepted.pop(day)[0], reason))
                    duplicates.add(day)
                    rejected.append(Rejection(ref, reason))
                else:
                    accepted[day] = (ref, bar)
        return accepted

    try:
        bars = parse(prices, "prices", PRICES)
        listed = parse(listings, "listings", KEY) if listings is not None else {}
    except (UnicodeDecodeError, csv.Error):
        raise ContractError("Expected well-formed UTF-8 CSV.") from None
    rows = [Evidence(day, bar, listed[day][0] if day in listed else None)
            for day, (_, bar) in bars.items()]
    rows.extend(Evidence(day, None, ref) for day, (ref, _) in listed.items() if day not in bars)
    dataset = from_file_rows(prices, rows, session_rule=session_rule, price_basis=price_basis,
                             listings=listings)
    sessions = [r.key.session for r in rows]
    first, last = min(sessions, default=None), max(sessions, default=None)
    check()
    return Preview(dataset, tuple(rejected), tuple(unsupported), first, last, len(bars), len(listed))
