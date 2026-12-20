"""Explicit one-ticker daily adapter using Drift's existing provider transport."""
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from drift_data.provider.errors import FailureCode, ProviderError
from drift_data.provider.sanitize import RawNumber, decode
from drift_data.provider.transport import Policy, Transport


class AdapterCode(StrEnum):
    INVALID_REQUEST = 'invalid_request'
    TICKER_NOT_FOUND = 'ticker_not_found'
    UNSUPPORTED_INSTRUMENT = 'unsupported_instrument'
    INVALID_RESPONSE = 'invalid_response'
    SYMBOL_MISMATCH = 'symbol_mismatch'


class AdapterError(ValueError):
    def __init__(self, code):
        self.code = AdapterCode(code)
        messages = {
            AdapterCode.INVALID_REQUEST: 'Enter a supported ticker and valid date range of at most five years.',
            AdapterCode.TICKER_NOT_FOUND: 'Ticker not found. Check the symbol and try again.',
            AdapterCode.UNSUPPORTED_INSTRUMENT: 'This instrument is not a supported active US-listed USD stock or ETF.',
            AdapterCode.INVALID_RESPONSE: 'The provider returned an invalid response. Try again later.',
            AdapterCode.SYMBOL_MISMATCH: 'The provider returned data for a different ticker.',
        }
        super().__init__(messages[self.code])


@dataclass(frozen=True)
class DailyRequest:
    ticker: str
    start: date
    end: date
    adjusted: bool = False
    parent_id: str | None = None

    def __post_init__(self):
        if self.parent_id is not None and not re.fullmatch('[0-9a-f]{64}', self.parent_id):
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        if type(self.adjusted) is not bool:
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        if not isinstance(self.ticker, str):
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        ticker = self.ticker.strip().upper()
        if not re.fullmatch(r'[A-Z0-9]{1,10}(?:[.\-][A-Z0-9]{1,5})?', ticker):
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        if type(self.start) is not date or type(self.end) is not date or self.start > self.end:
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        try:
            latest = self.start.replace(year=self.start.year + 5)
        except ValueError:
            try:
                latest = self.start.replace(year=self.start.year + 5, day=28)
            except ValueError:
                latest = date.max
        if self.end > latest:
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        object.__setattr__(self, 'ticker', ticker)


@dataclass(frozen=True)
class Instrument:
    ticker: str
    name: str
    instrument_type: str
    currency: str
    exchange: str


@dataclass(frozen=True)
class DailyResult:
    instrument: Instrument
    request: DailyRequest
    pages: object


class _TickerTransport(Transport):
    """Constrain the existing transport to one exact ticker and endpoint at a time."""
    def __init__(self, credential, **kwargs):
        super().__init__(credential, **kwargs)
        self.bound_path = None
        self.bound_symbol = None
        self.validation_path = None
        self.bound_adjusted = False

    def _adjusted(self, path):
        return self.bound_adjusted

    def _url(self, raw, *, original_path=None, symbol=None):
        try:
            if not isinstance(raw, str) or len(raw) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in raw):
                raise ValueError()
            parts = urlsplit(raw)
            if parts.path != self.bound_path or original_path not in (None, self.bound_path):
                raise ValueError()
            if original_path and self.bound_path.startswith('/v3/reference/'):
                raise ValueError()
            for key, value in parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True, max_num_fields=64):
                if key.lower() in ('apikey', 'api_key', 'authorization', 'token', 'access_token', 'password', 'secret', 'cookie', 'set-cookie'):
                    continue
                expected = {'adjusted': 'true' if self.bound_adjusted else 'false', 'sort': 'asc', 'limit': '50000'}
                if self.bound_path.startswith('/v3/reference/') or (key != 'cursor' and expected.get(key) != value):
                    raise ValueError()
                if key == 'cursor' and not value:
                    raise ValueError()
            surrogate = urlunsplit((parts.scheme, parts.netloc, self.validation_path, parts.query, parts.fragment))
            validated = super()._url(surrogate, original_path=self.validation_path if original_path else None,
                                     symbol='XOM' if symbol is not None else None)
            clean = urlsplit(validated)
            result = urlunsplit((clean.scheme, clean.netloc, self.bound_path, clean.query, ''))
            if self._credential._value in result:
                raise ValueError()
            return result
        except (TypeError, ValueError, UnicodeError):
            raise ProviderError(FailureCode.URL) from None

    def _envelope(self, payload, path, symbol):
        if isinstance(payload, dict):
            results = payload.get('results')
            records = [payload]
            if isinstance(results, dict):
                records.append(results)
            elif isinstance(results, list):
                records.extend(row for row in results if isinstance(row, dict))
            for record in records:
                for field in ('ticker', 'symbol'):
                    if field in record and record[field] != self.bound_symbol:
                        raise AdapterError(AdapterCode.SYMBOL_MISMATCH)
        return super()._envelope(payload, path, self.bound_symbol, adjusted=self.bound_adjusted)

    def fetch_bound(self, path, surrogate_path, symbol, query='', *, adjusted=False, on_page=None, resume_pages=()):
        if not self._online:
            raise ProviderError(FailureCode.OFFLINE)
        with self._lock:
            self.bound_path, self.validation_path, self.bound_symbol = path, surrogate_path, symbol
            self.bound_adjusted = adjusted
            try:
                url = 'https://api.massive.com' + path + query
                return self._fetch(url, on_page=on_page, resume_pages=resume_pages)
            finally:
                self.bound_path = self.validation_path = self.bound_symbol = None
                self.bound_adjusted = False


class DailyProvider:
    """Resolve one active US-listed USD stock/ETF and retrieve daily bars."""
    def __init__(self, credential, *, online=False, adapter=None, policy=None, **transport_options):
        if policy is None:
            policy = Policy(allowed_hosts=('api.massive.com',))
        if policy.allowed_hosts != ('api.massive.com',):
            raise ValueError('The daily adapter requires the fixed Massive host.')
        self._transport = _TickerTransport(credential, online=online, adapter=adapter,
                                           policy=policy, **transport_options)

    def resolve(self, ticker):
        request = DailyRequest(ticker, date(2025, 1, 1), date(2025, 1, 1))
        encoded = quote(request.ticker, safe='')
        path = '/v3/reference/tickers/' + encoded
        try:
            chain = self._transport.fetch_bound(path, '/v3/reference/tickers/XOM', request.ticker)
        except ProviderError as error:
            if error.http_status == 404:
                raise AdapterError(AdapterCode.TICKER_NOT_FOUND) from None
            raise
        payload = decode(chain.pages[0].sanitized_body)
        result = payload.get('results')
        if not isinstance(result, dict) or result.get('ticker') != request.ticker:
            raise AdapterError(AdapterCode.INVALID_RESPONSE)
        name, exchange = result.get('name'), result.get('primary_exchange')
        if not isinstance(name, str) or not name or not isinstance(exchange, str) or not exchange:
            raise AdapterError(AdapterCode.INVALID_RESPONSE)
        if (exchange not in {'XNYS', 'XNAS', 'XASE', 'ARCX', 'BATS', 'IEXG', 'MEMX'}
                or result.get('active') is not True or result.get('market') != 'stocks'
                or result.get('locale') != 'us' or result.get('currency_name') != 'usd'
                or result.get('type') not in ('CS', 'ETF')):
            raise AdapterError(AdapterCode.UNSUPPORTED_INSTRUMENT)
        return Instrument(result['ticker'], name, result['type'], 'USD', exchange)

    def fetch(self, request, *, on_page=None, on_instrument=None, instrument=None, resume_pages=()):
        if not isinstance(request, DailyRequest):
            raise AdapterError(AdapterCode.INVALID_REQUEST)
        if instrument is None:
            instrument = self.resolve(request.ticker)
            if on_instrument is not None:
                on_instrument(instrument)
        if instrument.ticker != request.ticker:
            raise AdapterError(AdapterCode.SYMBOL_MISMATCH)
        ticker = quote(instrument.ticker, safe='')
        suffix = f'/range/1/day/{request.start.isoformat()}/{request.end.isoformat()}'
        path = '/v2/aggs/ticker/' + ticker + suffix
        surrogate = '/v2/aggs/ticker/XOM' + suffix
        def checked_page(page):
            payload = decode(page.sanitized_body)
            for row in payload.get('results') or []:
                for key in ('o', 'h', 'l', 'c', 'v', 't'):
                    value = row.get(key)
                    if not isinstance(value, RawNumber):
                        raise AdapterError(AdapterCode.INVALID_RESPONSE)
                    try:
                        number = Decimal(value)
                        if not number.is_finite() or number < 0:
                            raise ValueError()
                    except (InvalidOperation, ValueError):
                        raise AdapterError(AdapterCode.INVALID_RESPONSE) from None
                if not row['t'].isdigit():
                    raise AdapterError(AdapterCode.INVALID_RESPONSE)
            if on_page is not None:
                on_page(page)
        adjustment = 'true' if request.adjusted else 'false'
        chain = self._transport.fetch_bound(path, surrogate, instrument.ticker,
                                           f'?adjusted={adjustment}&sort=asc&limit=50000',
                                           adjusted=request.adjusted, on_page=checked_page,
                                           resume_pages=resume_pages)
        return DailyResult(instrument, request, chain)
