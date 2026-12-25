"""Local options workspace. Each online step runs at most one chain or contract day."""
from datetime import date, datetime
import json
import re
from types import SimpleNamespace

from drift_data.option_audit import audit
from drift_data.option_download import cancel, read_job, run, start, summary
from drift_data.option_plan import read_chain, save_plan
from drift_data.options import Selection, acquire
from drift_data.provider.errors import FailureCode, ProviderError
from drift_data.provider.http import HTTPSAdapter
from drift_data.schemas import ContractError
from drift_data.storage.store import Store, StorageError

from .connection import EASTERN, FixtureAdapter, InputError
from .download_store import scheduled_sessions


class SessionAdapter:
    """Recheck the browser session before dispatch, including retries after a wait."""
    def __init__(self, app, session_id, credential):
        self.app, self.session_id, self.credential = app, session_id, credential
        self.adapter = FixtureAdapter() if app.fixture else HTTPSAdapter()

    def send(self, url, headers, **limits):
        with self.app.lock:
            self.app._expire()
            session = self.app.session
            if (not session or session['id'] != self.session_id
                    or session['connection'].credential is not self.credential):
                raise ProviderError(FailureCode.CREDENTIAL)
        return self.adapter.send(url, headers, **limits)


def schedule(data):
    first, last = date.fromisoformat(data['start']), date.fromisoformat(data['end'])
    expiries = sorted({date.fromisoformat(value) for value in data.get('expiries', [])})
    if 'expiries' in data and not expiries:
        raise ValueError()
    if (not isinstance(data['symbol'], str) or not re.fullmatch(r'[A-Z0-9]{1,10}(?:[.\-][A-Z0-9]{1,5})?', data['symbol'])
            or not 0 <= (last-first).days <= 92
            or not date(2014, 6, 2) <= first <= last < datetime.now(EASTERN).date()
            or len(expiries) > 4 or any(e < first or e.year > 2099 for e in expiries)):
        raise ValueError()
    requests = [dict(symbol=data['symbol'], session=str(day), expiry=str(expiry) if expiry else None)
                for day in scheduled_sessions(first, last) for expiry in expiries or [None] if expiry is None or day <= expiry]
    if not 1 <= len(requests) <= 64:
        raise InputError('RANGE', 'Choose a range covering 1 to 64 session and expiration pairs.')
    return requests


def describe(store, job, *, detail=False):
    plan, state = read_job(store, job)
    tasks = plan['tasks']
    symbols = {t['symbol'] for t in tasks}
    observed = sum(1 for result in state['results'] if result and result['status'] == 'observed')
    item = dict(summary(state), symbols=sorted(symbols), start=tasks[0]['session'],
                end=tasks[-1]['session'], contracts=len({t['ticker'] for t in tasks}),
                bars=observed)
    if not detail:
        return item
    report = audit(SimpleNamespace(data_root=store.root), job)
    terms = {}
    for snapshot in plan['chains']:
        _, rows = read_chain(store, snapshot)
        terms.update({row['contract_id']: row for row in rows})
    bars = {(b['session'], b['contract_id']): b for b in report['option_daily_bars']}
    history = []
    for task, coverage in zip(tasks, report['option_coverage'], strict=True):
        contract = terms[task['contract_id']]
        bar = bars.get((task['session'], task['contract_id']))
        history.append(dict(session=task['session'], expiry=task['expiry'], ticker=task['ticker'],
                            symbol=task['symbol'], right=contract['right'], strike=contract['strike'],
                            contract_id=task['contract_id'], style=contract['exercise_style'],
                            shares=contract['shares_per_contract'], status=coverage['status'],
                            close=bar['close'] if bar else None, volume=bar['volume_contracts'] if bar else None))
    return dict(item, history=history, adjustments=report['capabilities']['adjustments'])


def catalog(root):
    jobs = root / 'options' / 'jobs'
    if not jobs.is_dir():
        return []
    store = Store(root)
    items = []
    for path in sorted(jobs.iterdir(), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        if path.is_symlink() or not re.fullmatch('[a-f0-9]{32}', path.name):
            continue
        try:
            item = describe(store, path.name)
            item['updated'] = datetime.fromtimestamp((path / 'state.json').stat().st_mtime, EASTERN).isoformat()
            items.append(item)
        except (StorageError, ValueError, OSError, KeyError, TypeError):
            items.append({'unavailable': True})
    return items


def perform(root, action, data, access):
    if action == 'schedule':
        if not isinstance(data['symbol'], str):
            raise InputError('TICKER', 'Enter one underlying ticker, such as AAPL or SPY.')
        data = dict(data, symbol=data['symbol'].strip().upper())
        return {'requests': schedule(data)}
    if action == 'discover':
        selection = Selection(data['symbol'], date.fromisoformat(data['session']),
                              date.fromisoformat(data['expiry']) if data['expiry'] is not None else None)
        result = acquire(root, selection, **access)
        if result['status'] not in ('observed', 'empty'):
            if result.get('http_status') == 429:
                raise InputError('THROTTLED', 'Massive rate limit reached. Wait and retry to resume.')
            if result.get('http_status') in (401, 403):
                raise InputError('ACCESS', 'Check your Massive key and options access.')
            raise InputError('DISCOVERY', 'Incomplete listings. Retry to resume, or shorten the range.')
        if selection.expiry is None:
            _, rows = read_chain(Store(root), result['snapshot'])
            result['listings'] = [[r['expiration'], r['right'], r['strike'], r['ticker']] for r in rows]
        return result
    if action == 'preview':
        if not isinstance(data['chains'], list) or not 1 <= len(data['chains']) <= 64:
            raise ValueError()
        store = Store(root)
        listings = [read_chain(store, snapshot) for snapshot in data['chains']]
        if any(selection.expiry is None for selection, _ in listings):
            expected = schedule({k: data[k] for k in ('symbol', 'start', 'end')})
            actual = [dict(symbol=s.underlying, session=str(s.session), expiry=None)
                      for s, _ in listings if s.expiry is None]
            if actual != expected or len(actual) != len(listings):
                raise InputError('INCOMPLETE', 'Finish finding listings for the selected dates.')
            if not any(rows for _, rows in listings):
                raise InputError('NO_LISTINGS', 'No options listed. Check the ticker or change the dates.')
        if listings and not any(rows for _, rows in listings):
            names = ', '.join(sorted({selection.underlying for selection, _ in listings}))
            expiries = ', '.join(sorted({str(selection.expiry) for selection, _ in listings}))
            raise InputError('NO_LISTINGS',
                             f'Massive returned no listed contracts for {names}, expiration {expiries}, '
                             f'across {len(listings)} session and expiration checks. '
                             'No strike filters were applied to those listings. '
                             'Choose an expiration listed for this underlying during the requested dates.')
        try:
            return save_plan(root, data['chains'], right=data['right'],
                             strike_min=data['low'] or None, strike_max=data['high'] or None,
                             expiries=data.get('expiries'))
        except ContractError as error:
            raise InputError('FILTERS', str(error)) from None
    if action == 'start':
        return start(root, data['plan'])
    if action == 'step':
        return run(root, data['job'], limit=1, **access)
    if action == 'cancel':
        return cancel(root, data['job'])
    raise ValueError()


def workspace(app):
    return app.workspace / 'fixture-options' if app.fixture else app.workspace


def export(app, job):
    from drift_data.option_export import export_bundle
    try:
        return export_bundle(workspace(app), job)
    except (StorageError, ProviderError, ValueError, OSError, KeyError, TypeError, ArithmeticError):
        raise InputError('EXPORT_FAILED', 'Finish the options job and verify its saved data before exporting.',
                         '409 Conflict') from None


def handle(app, env, session_id, action):
    root = workspace(app)
    try:
        if env['REQUEST_METHOD'] == 'GET':
            if action == 'library':
                return {'items': catalog(root)}
            if re.fullmatch('[a-f0-9]{32}', action):
                return describe(Store(root), action, detail=True)
            raise ValueError()
        size = int(env.get('CONTENT_LENGTH') or 0)
        if (env['REQUEST_METHOD'] != 'POST' or not 0 < size <= 8192
                or env.get('CONTENT_TYPE') != 'application/json' or env.get('QUERY_STRING')):
            raise ValueError()
        data = json.loads(env['wsgi.input'].read(size))
        if not isinstance(data, dict):
            raise ValueError()
        if action == 'comparison-replay':
            from drift_data.option_report import ReplayError, replay
            try:
                return replay(app.workspace, data['baseline'], data['candidate'], data['recipe'], jobs=root)
            except ReplayError as error:
                raise InputError('REPLAY_MISMATCH', str(error), '409 Conflict') from None
        if action in ('compare', 'comparison-export'):
            from drift_data.option_report import comparison_view, html_report, recipe
            report = comparison_view(app.workspace, data['baseline'], data['candidate'], jobs=root)
            if action == 'compare':
                return report
            if data['revision'] != report['revision']:
                raise InputError('STALE', 'Saved data changed. Check overlap again.', '409 Conflict')
            if data['format'] == 'html':
                return {'content': html_report(report)}
            if data['format'] == 'recipe':
                return {'content': recipe(app.workspace, report, jobs=root)}
            raise ValueError()
        if action == 'health':
            from drift_data.option_health import saved_health
            key = data['id']
            return saved_health(root if len(key) == 32 else app.workspace, key)
        with app.lock:
            app._expire()
            if not app.session or app.session['id'] != session_id:
                raise InputError('INVALID_SESSION', 'Reconnect to continue.', '403 Forbidden')
            connection = app.session['connection']
            credential = connection.credential
            if not credential:
                raise InputError('CREDENTIAL_REQUIRED', 'Connect to Massive to continue.', '409 Conflict')
            if connection.busy:
                raise InputError('BUSY', 'Wait for the current request to finish.', '409 Conflict')
            if action == 'start' and (not app.session.get('option_plan')
                                      or app.session['option_plan'] != data['plan']):
                raise InputError('INVALID_PREVIEW', 'Review the options request again.')
            if action in ('schedule', 'discover', 'preview'):
                app.session.pop('option_plan', None)
            connection.busy = True
        try:
            access = dict(online=True, credential=credential, share_dispatch=not app.fixture,
                          adapter=SessionAdapter(app, session_id, credential))
            result = perform(root, action, data, access)
            with app.lock:
                if not app.session or app.session['id'] != session_id:
                    raise InputError('INVALID_SESSION', 'Reconnect to continue.', '403 Forbidden')
                if action == 'preview':
                    app.session['option_plan'] = result['plan']
                if action == 'start':
                    app.session.pop('option_plan', None)
            return result
        finally:
            with app.lock:
                connection.busy = False
    except InputError:
        raise
    except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError, OverflowError):
        raise InputError('INVALID_OPTIONS', 'Check the dates, expiration and option filters.') from None
    except (ProviderError, StorageError, OSError):
        raise InputError('OPTIONS_UNAVAILABLE', 'Check your connection and saved options data, then retry.',
                         '409 Conflict') from None
