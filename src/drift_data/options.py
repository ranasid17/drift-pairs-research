"""One dated option chain or independent single-contract access probe."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from .acquisition.plan import private_root
from .option_tables import validate_table
from .provider.aggregate_contract import NY
from .provider.auth import resolve_credential
from .provider.dispatch import read_dispatch, record_dispatch, remaining_wait
from .provider.doctor import atomic
from .provider.errors import FailureCode, ProviderError
from .provider.http import HTTPSAdapter
from .provider.probe_calendar import freeze
from .provider.sanitize import RawNumber, decode
from .provider.transport import Policy, Transport
from .schemas import ContractError
from .storage.store import Store, canonical, digest

REFERENCE = "/v3/reference/options/contracts"
HOST = "api.massive.com"
OPTION = re.compile(r"O:([A-Z][A-Z0-9.\-]{0,14}?)([0-9]?)([0-9]{6})([CP])([0-9]{8})")


@dataclass(frozen=True)
class Selection:
    underlying: str
    session: date
    expiry: date | None
    contract: str | None = None

    def __post_init__(self):
        if (not isinstance(self.underlying, str)
                or not re.fullmatch(r"[A-Z0-9]{1,10}(?:[.\-][A-Z0-9]{1,5})?", self.underlying)):
            raise ValueError("Unsupported underlying.")
        if self.expiry is not None and not 2000 <= self.expiry.year <= 2099:
            raise ValueError("Unsupported expiry century.")
        if self.contract is not None:
            if self.expiry is None:
                raise ValueError("Contract expiry required.")
            self.match(self.contract)
            if self.session > self.expiry:
                raise ValueError("Expired contract.")

    def match(self, ticker):
        match = OPTION.fullmatch(ticker) if isinstance(ticker, str) else None
        if (not match
                or not re.fullmatch(re.escape(re.sub(r"[.\-]", "", self.underlying)) + r"[0-9]?",
                                    re.sub(r"[.\-]", "", match[1] + match[2]))
                or match[3] != self.expiry.strftime("%y%m%d")):
            raise ContractError("Option identity mismatch.")
        return match

    @property
    def partition(self):
        symbol = self.underlying.replace(".", "-dot-")
        contract = self.contract
        if contract and "." in contract:
            contract = digest(contract.encode())[:32]
        return f"options-v1_{symbol}_{self.session}_{self.expiry or 'all'}_{contract or 'chain'}".replace(":", "-")

    @property
    def path(self):
        if self.contract:
            return f"/v2/aggs/ticker/{self.contract}/range/1/day/{self.session}/{self.session}"
        return REFERENCE

    @property
    def filters(self):
        if self.contract:
            return {"adjusted": "false", "limit": "1"}
        return {"underlying_ticker": self.underlying, "as_of": str(self.session),
                **({"expiration_date": str(self.expiry)} if self.expiry else {}),
                "expired": "false", "limit": "1000"}

    @property
    def url(self):
        return f"https://{HOST}{self.path}?{urlencode(self.filters)}"


def terms(selection, row):
    if selection.expiry is None:
        expiry = row.get("expiration_date")
        if not isinstance(expiry, str):
            raise ContractError("Missing expiration.")
        selection = Selection(selection.underlying, selection.session, date.fromisoformat(expiry))
    ticker = row.get("ticker")
    match = selection.match(ticker)
    strike = row.get("strike_price")
    shares = row.get("shares_per_contract")
    correction = row.get("correction")
    if (selection.session > selection.expiry or row.get("underlying_ticker") != selection.underlying
            or row.get("expiration_date") != str(selection.expiry)
            or row.get("contract_type") != {"C": "call", "P": "put"}[match[4]]
            or not isinstance(strike, RawNumber) or Decimal(strike) <= 0 or Decimal(strike) != Decimal(match[5]) / 1000
            or shares is not None and (not isinstance(shares, RawNumber) or Decimal(shares) <= 0)
            or correction is not None and (not isinstance(correction, RawNumber) or not correction.isdigit())):
        raise ContractError("Invalid option terms.")
    return {
        "ticker": ticker, "underlying": selection.underlying, "expiration": str(selection.expiry),
        "right": row["contract_type"], "strike": str(strike),
        "exercise_style": row.get("exercise_style"), "shares_per_contract": shares,
        "additional_underlyings": row.get("additional_underlyings"),
        "correction": int(correction) if correction is not None else None,
    }


def reconstruct(selection, snapshot, pages):
    contracts, listings = [], []
    for index, body in enumerate(pages, 1):
        for offset, row in enumerate(decode(body).get("results") or []):
            values = terms(selection, row)
            common = {"schema_version": 1, "snapshot_id": snapshot,
                      "source_ref": f"{selection.partition}/{index}/results/{offset}",
                      "contract_id": digest(canonical(values))}
            contracts.append({**common, **values})
            listings.append({**common, "session": str(selection.session), "ticker": values["ticker"]})
    validate_table("option_contracts", contracts)
    validate_table("option_listings", listings)
    return {"option_contracts": contracts, "option_listings": listings}


class OptionTransport(Transport):
    def __init__(self, selection, credential, **kwargs):
        super().__init__(credential, policy=Policy(allowed_hosts=(HOST,), max_pages=10,
                                                max_attempts=2), **kwargs)
        self.selection = selection
        self.paths = re.compile(re.escape(selection.path))
        self.query_keys = set(selection.filters) | {"cursor"}

    def _url(self, raw, *, original_path=None, symbol=None):
        clean = super()._url(raw, original_path=original_path, symbol=symbol)
        params = dict(parse_qsl(urlsplit(clean).query, keep_blank_values=True))
        cursor = params.pop("cursor", None)
        if original_path is None:
            if cursor is not None or params != self.selection.filters:
                raise ProviderError(FailureCode.URL)
        elif self.selection.contract or not cursor or not params.items() <= self.selection.filters.items():
            raise ProviderError(FailureCode.URL)
        return clean

    def _envelope(self, payload, path, symbol):
        rows, field, version = super()._envelope(
            payload, path, self.selection.contract, option_contracts=path == REFERENCE
        )
        if payload.get("status") not in ("OK", "DELAYED"):
            raise ProviderError(FailureCode.RESPONSE)
        if not self.selection.contract:
            try:
                for row in rows:
                    terms(self.selection, row)
            except (ValueError, InvalidOperation):
                raise ProviderError(FailureCode.RESPONSE) from None
        else:
            if payload.get("ticker") != self.selection.contract or len(rows) > 1:
                raise ProviderError(FailureCode.RESPONSE)
            for row in rows:
                validate_probe(self.selection, row)
        return rows, field, version


def validate_probe(selection, row):
    if not all(isinstance(row.get(key), RawNumber) for key in ("o", "h", "l", "c", "v", "t")):
        raise ProviderError(FailureCode.RESPONSE)
    if not re.fullmatch("[0-9]{13}", row["t"]):
        raise ProviderError(FailureCode.RESPONSE)
    stamp = datetime.fromtimestamp(int(row["t"]) / 1000, NY)
    try:
        low, high = Decimal(row["l"]), Decimal(row["h"])
        valid = (0 < low <= Decimal(row["o"]) <= high and low <= Decimal(row["c"]) <= high
                 and Decimal(row["v"]) > 0)
    except InvalidOperation:
        valid = False
    if stamp.date() != selection.session or not valid:
        raise ProviderError(FailureCode.RESPONSE)


class DispatchAdapter:
    def __init__(self, root, adapter):
        self.root = root
        self.adapter = adapter

    def send(self, url, headers, **limits):
        record_dispatch(self.root, datetime.now(timezone.utc).isoformat(), atomic)
        return self.adapter.send(url, headers, **limits)


def acquire(root, selection, *, online=False, credential=None, adapter=None, share_dispatch=True):
    if online is not True:
        raise ProviderError(FailureCode.OFFLINE)
    now = datetime.now(timezone.utc)
    if (selection.session >= now.astimezone(NY).date()
            or not any(s["date"] == str(selection.session) for s in freeze(now)["sessions"])):
        raise ValueError("Expected a prior exchange session.")
    if not share_dispatch and adapter is None:
        raise ValueError("Live requests require shared dispatch.")
    dispatch = DispatchAdapter(root, adapter or HTTPSAdapter()) if share_dispatch else adapter
    transport = OptionTransport(selection, credential or resolve_credential(), online=True, adapter=dispatch)
    private_root(root)
    store = Store(root)
    key = digest(canonical({"version": 1, "url": selection.url}))
    with store._lock("doctor", "invocation"):
        if share_dispatch:
            transport._next_allowed = time.monotonic() + remaining_wait(read_dispatch(root))
        snapshot = store.begin_snapshot(key, [selection.partition])
        try:
            _, chain = store.acquire_partition(snapshot, key, selection.partition, transport,
                                               selection.url, online=True)
            if not selection.contract:
                reconstruct(selection, snapshot, [page.sanitized_body for page in chain.pages])
        except ProviderError as error:
            return {"snapshot": snapshot, "status": error.code.value, "http_status": error.http_status}
        except ContractError:
            return {"snapshot": snapshot, "status": "invalid_terms"}
        store.publish_snapshot(snapshot, key)
    return inspect(root, selection, snapshot)


def inspect(root, selection, snapshot, *, include_tables=False):
    pages = Store(root).read_snapshot(snapshot)
    if set(pages) != {selection.partition}:
        raise ContractError("Snapshot selection mismatch.")
    bodies = pages[selection.partition]
    tables = {}
    if selection.contract:
        count = len(decode(bodies[0]).get("results") or [])
    else:
        tables = reconstruct(selection, snapshot, bodies)
        count = len(tables["option_listings"])
    return {**(tables if include_tables else {}), "snapshot": snapshot, "pages": len(bodies), "rows": count,
            "status": "observed" if count else "empty",
            "endpoint": "daily_probe" if selection.contract else "contracts"}
