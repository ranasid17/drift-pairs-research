"""Session-only reference checks and frozen daily previews."""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
import json
import math
import secrets
import time
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlsplit

import exchange_calendars

from drift_data.provider.auth import Credential
from drift_data.provider.aggregate_contract import DAILY_CONTRACT
from drift_data.provider.dispatch import read_dispatch, record_dispatch, remaining_wait
from drift_data.provider.doctor import atomic
from drift_data.provider.errors import FailureCode, ProviderError
from drift_data.provider.http import Response
from drift_data.provider.transport import Policy
from drift_data.storage.store import StorageError, Store
from .jobs import JobError
from .download_store import scheduled_sessions, read_download, DownloadError
from .provider_adapter import AdapterError, AdapterCode, DailyProvider, DailyRequest

EASTERN = ZoneInfo('America/New_York')
PREVIEW_SECONDS = 600


class InputError(Exception):
    def __init__(self, code, message, status='422 Unprocessable Entity'):
        super().__init__(message)
        self.code = code
        self.status = status


def defaults():
    yesterday = datetime.now(EASTERN).date() - timedelta(days=1)
    calendar = exchange_calendars.get_calendar('XNYS')
    last = calendar.date_to_session(yesterday.isoformat(), direction='previous').date()
    return {'start': (last - timedelta(days=29)).isoformat(), 'end': last.isoformat()}


def request_for(data):
    try:
        ticker = DailyRequest(data['ticker'], date.min, date.min).ticker
    except AdapterError:
        raise InputError('INVALID_TICKER', 'Enter one ticker, such as AAPL or BRK.B.') from None
    if 'start' not in data:
        return ticker, None
    try:
        start, end = (date.fromisoformat(data[key]) for key in ('start', 'end'))
        if start.isoformat() != data['start'] or end.isoformat() != data['end']:
            raise ValueError()
    except (TypeError, ValueError):
        raise InputError('INVALID_DATE', 'Enter both dates in YYYY-MM-DD format.') from None
    if start > end:
        raise InputError('REVERSED_DATES', 'Choose an end date on or after the start date.')
    if end > datetime.now(EASTERN).date():
        raise InputError('FUTURE_DATE', 'Choose today or an earlier date in New York.')
    adjusted = data.get('adjusted', False)
    if type(adjusted) is not bool:
        raise InputError('INVALID_BASIS', 'Choose raw or split-adjusted prices.')
    try:
        return ticker, DailyRequest(ticker, start, end, adjusted)
    except AdapterError:
        raise InputError('RANGE_TOO_LONG', 'Choose a range of five calendar years or less.') from None


def plan_download(root, data):
    symbols = data['ticker']
    if not isinstance(symbols, str):
        raise InputError('INVALID_TICKER', 'Enter ticker symbols.')
    tickers = list(dict.fromkeys(t.strip().upper() for t in symbols.split(',')))
    if len(tickers) > 20:
        raise InputError('INVALID_TICKER', 'Enter at most 20 distinct tickers.')
    requests = tuple(request_for(dict(data, ticker=t))[1] for t in tickers)
    if 'parent_id' not in data:
        return requests, None
    try:
        parent = read_download(root, data['parent_id'])
    except (DownloadError, OSError):
        raise InputError('INVALID_PARENT', 'Reopen a verified saved dataset.') from None
    request = requests[0]
    if (len(requests) != 1 or request.ticker != parent['ticker'] or request.adjusted != parent['adjusted']
            or request.start.isoformat() != parent['start']):
        raise InputError('INVALID_PARENT', 'Keep the original ticker, start date and price basis.')
    start = date.fromisoformat(parent['end']) + timedelta(days=1)
    if start > request.end or not scheduled_sessions(start, request.end):
        raise InputError('NO_SESSIONS', 'No new trading sessions through that date.')
    if request.adjusted:
        note = 'Full refresh. A split can change earlier adjusted prices. The original stays saved.'
    else:
        request = replace(request, start=start)
        note = 'Append new dates from ' + start.isoformat() + '. The original stays saved.'
    return (replace(request, parent_id=data['parent_id']),), note


def credential_for(value):
    try:
        return Credential(value)
    except ProviderError:
        raise InputError('INVALID_KEY', 'Enter a valid Massive key without spaces.') from None


class FixtureAdapter:
    """Closed set of dummy keys and symbols. No HTTP fallback."""
    def __init__(self, *, slow=False):
        self.slow = slow
        self.rate_limited = False

    def send(self, url, headers, **options):
        key = headers['Authorization'].removeprefix('Bearer ')
        status = {'demo-connect': 200, 'demo-denied': 403, 'demo-offline': 503,
                  'demo-limit': 429}.get(key, 401)
        if status != 200:
            return Response(status, {}, b'{}')
        parts = urlsplit(url).path.split('/')
        if '/v3/reference/options/contracts' in url:
            params = parse_qs(urlsplit(url).query)
            symbol = params['underlying_ticker'][0]
            if 'expiration_date' not in params:
                rows = []
                for expiry in ('2025-12-05', '2025-12-19', '2026-01-16'):
                    if expiry == '2026-01-16' and params['as_of'][0] < '2025-12-03':
                        continue
                    page = self.send(url + '&expiration_date=' + expiry, headers, **options)
                    rows.extend(json.loads(page.body)['results'])
                return Response(200, {}, json.dumps({'status': 'OK', 'results': rows}).encode())
            expiry = date.fromisoformat(params['expiration_date'][0])
            day = date.fromisoformat(params['as_of'][0])
            rows = []
            if day <= expiry:
                strikes = [88, 90, 92] if symbol == 'XLE' else [105, 110, 115]
                if symbol == 'XLE' and day >= date(2025, 12, 5):
                    strikes = [s // 2 for s in strikes]
                for strike in strikes:
                    for code, right in [('C', 'call'), ('P', 'put')]:
                        rows.append(dict(ticker=f'O:{symbol}{expiry:%y%m%d}{code}{strike*1000:08d}',
                                         underlying_ticker=symbol, expiration_date=str(expiry),
                                         strike_price=strike, contract_type=right,
                                         exercise_style='american', shares_per_contract=100))
            return Response(200, {}, json.dumps({'status': 'OK', 'results': rows}).encode())
        if '/v2/aggs/ticker/O:' in url:
            ticker = parts[4]
            day = date.fromisoformat(parts[-1])
            stamp = datetime.combine(day, datetime.min.time(), EASTERN)
            base = round(2 + (day.day % 7) / 10 + int(ticker[-8:]) % 7000 / 1000, 2)
            rows = [] if ticker[-9] == 'P' and day.day % 3 == 0 else [
                dict(t=int(stamp.timestamp()*1000), o=base, h=round(base+1, 2), l=round(base-1, 2), c=round(base+.25, 2), v=120)]
            return Response(200, {}, json.dumps(dict(status='OK', ticker=ticker, adjusted=False,
                                                       results=rows)).encode())
        if '/v2/aggs/ticker/' in url:
            ticker, start, end = parts[4], date.fromisoformat(parts[-2]), date.fromisoformat(parts[-1])
            calendar = exchange_calendars.get_calendar('XNYS', start=(start-timedelta(days=10)).isoformat(),
                                                       end=(end+timedelta(days=10)).isoformat())
            sessions = calendar.sessions_in_range(start.isoformat(), end.isoformat())
            rows = []
            # AMD reproduces the UAT coverage shape using entirely synthetic bars.
            days = [session.date() for session in sessions]
            selected = ([day for day in days if date(2024, 12, 18) <= day <= date(2026, 12, 17)]
                        if ticker == 'AMD' else days[:30])
            for day in selected:
                hour = 21 if day >= date(2026, 12, 7) else 0
                stamp = datetime.combine(day if hour == 0 else day-timedelta(days=1),
                                         datetime.min.time(), EASTERN) + timedelta(hours=hour)
                base = 100
                if ticker == 'AMD':
                    elapsed = (day - date(2024, 12, 18)).days
                    base += elapsed // 18 - abs(elapsed % 89 - 44) // 3
                rows.append({'t': int(stamp.timestamp()*1000), 'o': base, 'h': base + 3,
                             'l': base - 1, 'c': base + 1, 'v': 1200})
            payload = {'status': 'OK', 'ticker': ticker, 'adjusted': parse_qs(urlsplit(url).query).get('adjusted') == ['true'], 'results': rows}
            if self.slow and len(rows) > 1:
                if parse_qs(urlsplit(url).query).get('cursor') == ['second']:
                    if ticker == 'SPY' and not self.rate_limited:
                        self.rate_limited = True
                        return Response(429, {'Retry-After': '15'}, b'{}')
                    time.sleep(6)
                    payload['results'] = rows[1:]
                else:
                    self.rate_limited = False
                    payload['results'] = rows[:1]
                    payload['next_url'] = urlsplit(url)._replace(query='cursor=second').geturl()
            return Response(200, {}, json.dumps(payload).encode())
        ticker = url.rsplit('/', 1)[-1]
        names = {'AMD': 'Advanced Micro Devices', 'AAPL': 'Apple Inc.', 'NVDA': 'NVIDIA Corporation', 'SPY': 'SPDR S&P 500 ETF Trust',
                 'BRK.B': 'Berkshire Hathaway Inc.', 'XOM': 'Exxon Mobil Corporation',
                 'XLE': 'Energy Select Sector SPDR Fund', 'TEST': 'Unsupported sample'}
        if ticker not in names:
            return Response(404, {}, b'{}')
        etf = ticker in ('SPY', 'XLE')
        result = dict(ticker=ticker, name=names[ticker], active=True, market='stocks',
                      locale='us', currency_name='usd', primary_exchange='ARCX' if etf else
                      'XNAS' if ticker in ('AMD', 'AAPL', 'NVDA') else 'XNYS',
                      type='ETF' if etf else 'WARRANT' if ticker == 'TEST' else 'CS')
        return Response(200, {}, json.dumps({'status': 'OK', 'results': result}).encode())


def reference(root, credential, ticker, fixture):
    # One attempt. A user can retry after the shared local reservation expires.
    policy = Policy(allowed_hosts=('api.massive.com',), max_attempts=1,
                    max_pages=1, deadline_seconds=10, read_timeout=8)
    provider = DailyProvider(credential, online=True, policy=policy,
                             adapter=FixtureAdapter() if fixture else None)
    try:
        if fixture:
            return provider.resolve(ticker)
        with Store(root, lock_timeout=.15)._lock('doctor', 'invocation'):
            wait = remaining_wait(read_dispatch(root))
            if wait:
                raise InputError('RATE_LIMIT', f'Try again in {math.ceil(wait)} seconds.', '429 Too Many Requests')
            record_dispatch(root, datetime.now(timezone.utc).isoformat(), atomic)
            return provider.resolve(ticker)
    except AdapterError as exc:
        if exc.code == AdapterCode.TICKER_NOT_FOUND:
            raise InputError('TICKER_NOT_FOUND', 'Ticker not found. Check the symbol.', '404 Not Found') from None
        if exc.code == AdapterCode.UNSUPPORTED_INSTRUMENT:
            raise InputError('UNSUPPORTED_INSTRUMENT', 'Choose an active US-listed USD common stock or ETF.') from None
    except ProviderError as exc:
        if exc.code == FailureCode.AUTH:
            raise InputError('CREDENTIAL_REJECTED', 'Key rejected. Check your key and reconnect.', '401 Unauthorized') from None
        if exc.code in (FailureCode.ACCESS, FailureCode.ENTITLEMENT):
            raise InputError('ACCESS_DENIED', 'Reference access denied. Check your subscription.', '403 Forbidden') from None
        if exc.http_status == 429:
            raise InputError('RATE_LIMIT', 'Provider rate limit reached. Try again later.', '429 Too Many Requests') from None
    except (StorageError, OSError):
        pass
    raise InputError('PROVIDER_UNAVAILABLE', 'Reference check unavailable. Try again later.', '503 Service Unavailable')


@dataclass(frozen=True)
class Preview:
    identifier: str
    request: DailyRequest
    expires: float
    batch: tuple = ()
    daily_contract: str = DAILY_CONTRACT
    schema: str = 'vendor_daily_download_v1'

    def response(self):
        return dict(preview_id=self.identifier, start=self.request.start.isoformat(),
                    end=self.request.end.isoformat(), frequency='day', adjusted=self.request.adjusted,
                    destination='Local workspace / downloads / v1', expires_in=PREVIEW_SECONDS)


class Connection:
    """One generation of an anonymous service session. Owned by the app lock."""
    def __init__(self):
        self.credential = None
        self.instrument = None
        self.preview = None
        self.busy = False

    def clear(self):
        self.credential = self.instrument = self.preview = None

    def job_inputs(self, preview_id, now):
        if not self.credential:
            raise JobError('CREDENTIAL_REQUIRED')
        if preview_id is None:
            return None, self.credential
        if (not self.preview or self.preview.identifier != preview_id or now >= self.preview.expires
                or self.preview.daily_contract != DAILY_CONTRACT or self.preview.schema != 'vendor_daily_download_v1'):
            raise JobError('INVALID_PREVIEW')
        return self.preview.batch or self.preview.request, self.credential

    def plan(self, requests, note, now):
        self.preview = Preview(secrets.token_urlsafe(32), requests[0], now + PREVIEW_SECONDS,
                               batch=requests if len(requests) > 1 else ())
        return dict(self.preview.response(), ticker=', '.join(r.ticker for r in requests),
                    note=note or 'Tickers are checked individually as the queue runs.')

    def finish(self, instrument, request, now):
        self.instrument = instrument
        result = dict(ticker=instrument.ticker, name=instrument.name, currency=instrument.currency,
                      exchange=instrument.exchange, type='ETF' if instrument.instrument_type == 'ETF' else 'Common stock')
        if request:
            self.preview = Preview(secrets.token_urlsafe(32), request, now + PREVIEW_SECONDS)
            result.update(self.preview.response())
        return result
