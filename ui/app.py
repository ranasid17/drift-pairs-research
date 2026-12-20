"""Loopback-only shell for the Drift download workspace."""
import argparse
import hmac
import hashlib
from decimal import Decimal, localcontext
from http.cookies import SimpleCookie
import json
import re
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
from urllib.parse import parse_qs

from waitress import create_server

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.jobs import JobError, JobWorker
from ui.connection import Connection, InputError, credential_for, defaults, reference, request_for
from ui.connection import FixtureAdapter
from ui.download_store import read_download, DownloadError, coverage_runs
from ui import library
from drift_data.provider.transport import Policy

PILOT_ID = '2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f'
UI_ROOT = Path(__file__).resolve().parent


def adjust_split_prices(rows, transitions):
    factors = {item['session_date']: item['split_factor'] for item in transitions}
    if len(factors) != len(transitions) or set(factors) != {row['session_date'] for row in rows}:
        raise ValueError('incomplete split coverage')
    cumulative = Decimal(1)
    with localcontext() as context:
        context.prec = 40
        for row in reversed(rows):
            factor = factors[row['session_date']]
            if factor is None or not factor.is_finite() or factor <= 0:
                raise ValueError('unknown split factor')
            for name in ('open', 'high', 'low', 'close'):
                if row[name] is not None:
                    row[name] = row[name] / cumulative
            cumulative *= factor


class Application:
    def __init__(self, workspace, pilot_root, port, *, jobs=None, job_session=None,
                 fixture=False, clock=time.monotonic, idle_seconds=1800):
        self.workspace = workspace
        self.pilot_root = pilot_root
        self.authority = f'127.0.0.1:{port}'
        self.session = None
        self.lock = threading.Lock()
        self.jobs = jobs
        self.job_session = job_session
        self.fixture = fixture
        self.clock = clock
        self.idle_seconds = idle_seconds if fixture else 1800
        self.timer = None
        self.closed = False

    def _disconnect(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        pending = False
        if self.session:
            connection = self.session['connection']
            pending = connection.busy
            connection.clear()
            self.session = None
        return bool((self.jobs and self.jobs.cancel_active()) or pending)

    def _expire(self):
        if self.session and self.clock() - self.session['last'] >= self.idle_seconds:
            self._disconnect()

    def _idle_check(self):
        with self.lock:
            if self.timer is not threading.current_thread():
                return
            self._expire()
            if self.session:
                self._schedule_expiry()

    def _schedule_expiry(self):
        remaining = self.idle_seconds - (self.clock() - self.session['last'])
        self.timer = threading.Timer(max(.01, remaining), self._idle_check)
        self.timer.daemon = True
        self.timer.start()

    def close(self):
        with self.lock:
            self.closed = True
            if self.timer:
                self.timer.cancel()
            if self.session:
                self.session['connection'].clear()
                self.session = None

    def job_inputs(self, session_id, preview_id):
        # U06 calls this adapter under the session lock.
        self._expire()
        if not self.session or self.session['id'] != session_id:
            raise JobError('CREDENTIAL_REQUIRED')
        return self.session['connection'].job_inputs(preview_id, self.clock())

    def response(self, start, status, data, headers=()):
        body = json.dumps(data).encode()
        start(status, [('Content-Type', 'application/json'), ('Content-Length', str(len(body))),
                       ('Cache-Control', 'no-store'), *headers])
        return [body]

    def error(self, start, status, code, message):
        return self.response(start, status, {'error': {'code': code, 'message': message, 'retryable': False}})

    def __call__(self, env, start):
        try:
            return self.handle(env, start)
        except InputError as exc:
            return self.error(start, exc.status, exc.code, str(exc))
        except Exception:
            return self.error(start, '500 Internal Server Error', 'INTERNAL_ERROR', 'The request could not be completed.')

    def handle(self, env, start):
        if env.get('HTTP_HOST') != self.authority:
            return self.error(start, '400 Bad Request', 'INVALID_HOST', 'Invalid host.')
        method, path = env['REQUEST_METHOD'], env['PATH_INFO']
        origin = env.get('HTTP_ORIGIN')
        expected = 'http://' + self.authority
        if (origin and origin != expected) or (method not in ('GET', 'HEAD') and origin != expected):
            return self.error(start, '403 Forbidden', 'INVALID_ORIGIN', 'Request origin is not allowed.')
        cookie = SimpleCookie()
        try:
            cookie.load(env.get('HTTP_COOKIE', ''))
            session_id = cookie['drift_session'].value if 'drift_session' in cookie else ''
        except Exception:
            session_id = ''
        with self.lock:
            if self.closed:
                return self.error(start, '503 Service Unavailable', 'STOPPED', 'Service stopped.')
            now = self.clock()
            self._expire()
            valid = bool(self.session and hmac.compare_digest(session_id, self.session['id']))
            if valid and method == 'GET' and path == '/api/v1/session/bootstrap':
                self.session['last'] = now
            if method == 'GET' and path == '/api/v1/session/bootstrap':
                if not valid:
                    if self.session:
                        return self.error(start, '409 Conflict', 'SESSION_BUSY', 'Another session is active.')
                    self.session = {'id': secrets.token_urlsafe(32), 'csrf': secrets.token_urlsafe(32),
                                    'last': now, 'connection': Connection()}
                    self._schedule_expiry()
                return self.response(start, '200 OK', {'csrf_token': self.session['csrf'],
                                     'connected': bool(self.session['connection'].credential),
                                     'fixture': self.fixture, 'idle_seconds': self.idle_seconds,
                                     'dates': defaults()},
                                     [('Set-Cookie', f"drift_session={self.session['id']}; Path=/; HttpOnly; SameSite=Strict")])
            if method not in ('GET', 'HEAD'):
                token = env.get('HTTP_X_CSRF_TOKEN', '')
                if not valid or not hmac.compare_digest(token, self.session['csrf']):
                    return self.error(start, '403 Forbidden', 'INVALID_SESSION', 'Session verification failed.')
                self.session['last'] = now
                if method == 'POST' and path == '/api/v1/session/disconnect':
                    disconnecting = self._disconnect()
                    return self.response(start, '200 OK',
                                         {'state': 'disconnecting' if disconnecting else 'disconnected'},
                                         [('Set-Cookie', 'drift_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')])
            if self.jobs and (path == '/api/v1/jobs' or path.startswith('/api/v1/jobs/')):
                if not valid:
                    return self.error(start, '403 Forbidden', 'INVALID_SESSION', 'Session verification failed.')
                return self.handle_job(env, start, method, path, session_id)
            if method == 'GET' and path == '/api/v1/session/status':
                if not valid:
                    return self.error(start, '403 Forbidden', 'INVALID_SESSION', 'Reconnect to continue.')
                connection = self.session['connection']
                preview = connection.preview
                return self.response(start, '200 OK', {
                    'connected': bool(connection.credential),
                    'idle_remaining': self.idle_seconds - (now - self.session['last']),
                    'preview_id': preview.identifier if preview and now < preview.expires else None,
                })
        if method == 'POST' and path in ('/api/v1/session/connect', '/api/v1/instruments/resolve',
                                         '/api/v1/downloads/preview'):
            return self.onboard(env, start, path, session_id)
        if method != 'GET':
            return self.error(start, '405 Method Not Allowed', 'METHOD_NOT_ALLOWED', 'Method not allowed.')
        if path in ('/', '/connection.js', '/library.js', '/coverage.js'):
            name, mime = ('index.html', 'text/html') if path == '/' else (path[1:], 'text/javascript')
            data = (UI_ROOT / name).read_bytes()
            start('200 OK', [('Content-Type', mime + '; charset=utf-8'), ('Content-Length', str(len(data))),
                             ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')])
            return [data]
        if path == '/health':
            return self.response(start, '200 OK', {'status': 'ok'})
        if path == '/api/v1/datasets' or path.startswith('/api/v1/datasets/'):
            try:
                query = parse_qs(env.get('QUERY_STRING', ''), keep_blank_values=True)
                if path == '/api/v1/datasets':
                    if set(query) - {'cursor', 'ticker'} or any(len(v) != 1 for v in query.values()):
                        raise ValueError()
                    return self.response(start, '200 OK', library.catalog(
                        self.workspace, query.get('cursor', [None])[0],
                        query.get('ticker', [None])[0]))
                match = re.fullmatch(r'/api/v1/datasets/([a-f0-9]{64})(?:/(bars|parquet))?', path)
                if not match:
                    return self.error(start, '404 Not Found', 'DATASET_NOT_FOUND', 'Dataset not found.')
                dataset_id, action = match.groups()
                if action == 'bars':
                    if query == {'view': ['full']}:
                        return self.response(start, '200 OK', library.bars(
                            self.workspace, dataset_id, full=True))
                    if set(query) - {'offset'} or any(len(v) != 1 for v in query.values()):
                        raise ValueError()
                    return self.response(start, '200 OK', library.bars(
                        self.workspace, dataset_id, int(query.get('offset', ['0'])[0])))
                if query:
                    raise ValueError()
                info = library.dataset(self.workspace, dataset_id)
                if action == 'parquet':
                    basis = '-split-adjusted' if info['adjusted'] else '-raw'
                    filename = f"drift-{info['ticker']}{basis}.parquet"
                    target = self.workspace / 'downloads/v1/datasets' / dataset_id / 'bars.parquet'
                    source = target.open('rb')
                    start('200 OK', [('Content-Type', 'application/vnd.apache.parquet'),
                                     ('Content-Length', str(target.stat().st_size)),
                                     ('Content-Disposition', f'attachment; filename="{filename}"'),
                                     ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')])
                    def chunks():
                        with source:
                            yield from iter(lambda: source.read(65536), b'')
                    return env['wsgi.file_wrapper'](source, 65536) if 'wsgi.file_wrapper' in env else chunks()
                info['coverage_runs'] = coverage_runs(info['start'], info['end'], info['coverage'])
                return self.response(start, '200 OK', info)
            except library.DatasetNotFound:
                return self.error(start, '404 Not Found', 'DATASET_NOT_FOUND', 'Dataset not found.')
            except (DownloadError, OSError):
                return self.error(start, '409 Conflict', 'ARTIFACT_INVALID', 'Dataset is unavailable or failed verification.')
            except ValueError:
                return self.error(start, '400 Bad Request', 'INVALID_REQUEST', 'Invalid library request.')
        if path == f'/api/v1/pilot/{PILOT_ID}/bars':
            query = parse_qs(env.get('QUERY_STRING', ''), keep_blank_values=True)
            if set(query) - {'symbol', 'basis'} or query.get('symbol') not in (['XOM'], ['XLE']) or query.get('basis', ['raw']) not in (['raw'], ['split']):
                return self.error(start, '400 Bad Request', 'INVALID_SYMBOL', 'Choose XOM or XLE.')
            symbol = query['symbol'][0]
            try:
                if self.pilot_root is None:
                    raise ValueError('missing pilot root')
                relative = Path('configs/data/normalizations') / PILOT_ID / 'daily_prices.parquet'
                current = self.pilot_root
                for part in relative.parts:
                    current = current / part
                    if current.is_symlink():
                        raise ValueError('symlink')
                if not current.resolve().is_relative_to(self.pilot_root):
                    raise ValueError('escape')
                import pyarrow.parquet as pq
                columns = ['instrument_id', 'session_date', 'open', 'high', 'low', 'close', 'volume', 'close_valid']
                rows = pq.read_table(current, columns=columns, filters=[('instrument_id', '=', symbol)]).to_pylist()
                if len(rows) > 1000:
                    raise ValueError('preview limit')
                rows.sort(key=lambda row: row['session_date'])
                if query.get('basis', ['raw']) == ['split']:
                    # Bind the factors and prices to the accepted pilot artifact.
                    expected_hashes = {
                        'daily_prices.parquet': 'c25d52ad79b1e6719f7790325dec3781b2b61c33fd3c15095668c8d4ce935518',
                        'returns.parquet': '858de70e9d00a512903742d438657c8b52137ded19d36d7a0603df3f3cdf1a4c',
                    }
                    paths = [current, current.parent / 'returns.parquet']
                    for path in paths:
                        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hashes[path.name]:
                            raise ValueError('pilot integrity')
                    transitions = pq.read_table(paths[1], columns=['instrument_id', 'session_date', 'split_factor'],
                                                filters=[('instrument_id', '=', symbol)]).to_pylist()
                    adjust_split_prices(rows, transitions)
                for row in rows:
                    row['session_date'] = row['session_date'].isoformat()
                    for name in ('open', 'high', 'low', 'close', 'volume'):
                        row[name] = str(row[name]) if row[name] is not None else None
                return self.response(start, '200 OK', {'dataset': PILOT_ID, 'symbol': symbol, 'rows': rows})
            except Exception:
                if query.get('basis', ['raw']) == ['split']:
                    return self.error(start, '409 Conflict', 'ADJUSTMENT_UNAVAILABLE', 'Split-adjusted prices are unavailable for this pilot data.')
                return self.error(start, '404 Not Found', 'PILOT_UNAVAILABLE', 'The local pilot data is unavailable.')
        return self.error(start, '404 Not Found', 'NOT_FOUND', 'Resource not found.')

    def onboard(self, env, start, path, session_id):
        connecting = path.endswith('/connect')
        fields = {'api_key'} if connecting else {'ticker'}
        if path.endswith('/preview'):
            fields.update(('start', 'end'))
        try:
            size = int(env.get('CONTENT_LENGTH') or 0)
            if (not 0 < size <= 2048 or env.get('QUERY_STRING')
                    or env.get('CONTENT_TYPE') != 'application/json'):
                raise ValueError()
            def unique_fields(pairs):
                if len(dict(pairs)) != len(pairs):
                    raise ValueError()
                return dict(pairs)
            data = json.loads(env['wsgi.input'].read(size), object_pairs_hook=unique_fields)
            optional = {'adjusted'} if 'start' in fields else set()
            if not isinstance(data, dict) or not fields <= data.keys() <= fields | optional:
                raise ValueError()
        except (ValueError, RecursionError):
            raise InputError('INVALID_REQUEST', 'Check the submitted fields.', '400 Bad Request') from None
        with self.lock:
            self._expire()
            if not self.session or session_id != self.session['id']:
                raise InputError('INVALID_SESSION', 'Reconnect to continue.', '403 Forbidden')
            connection = self.session['connection']
            if connection.busy:
                raise InputError('BUSY', 'A reference check is in progress.', '409 Conflict')
            connection.preview = None
            if connecting:
                connection.clear()
                credential = credential_for(data.pop('api_key'))
                ticker, request = 'AAPL', None
            else:
                credential = connection.credential
                if not credential:
                    raise InputError('CREDENTIAL_REQUIRED', 'Connect first.', '409 Conflict')
                ticker, request = request_for(data)
            cached = connection.instrument
            connection.busy = True
        try:
            # Disconnect and shutdown can invalidate the session during this call.
            instrument = (cached if cached and cached.ticker == ticker else
                          reference(self.workspace, credential, ticker, self.fixture))
            with self.lock:
                self._expire()
                if not self.session or self.session['connection'] is not connection:
                    raise InputError('INVALID_SESSION', 'Reconnect to continue.', '403 Forbidden')
                if connecting:
                    connection.credential = credential
                    connection.instrument = instrument
                    result = {'connected': True, 'access': 'limited_check'}
                else:
                    result = connection.finish(instrument, request, self.clock())
                return self.response(start, '200 OK', result)
        except InputError as exc:
            if exc.code == 'CREDENTIAL_REJECTED':
                with self.lock:
                    connection.clear()
            raise
        finally:
            with self.lock:
                connection.busy = False

    def handle_job(self, env, start, method, path, session_id):
        item = re.fullmatch(r'/api/v1/jobs/([a-f0-9]{32})(?:/(cancel|resume))?', path)
        try:
            if path == '/api/v1/jobs' and method == 'GET':
                result = {'items': self.jobs.pending()}
                if 'HTTP_X_SUBMISSION_KEY' in env:
                    result['submitted_job'] = self.jobs.submitted_job(env['HTTP_X_SUBMISSION_KEY'])
                return self.response(start, '200 OK', result)
            if item and method == 'GET' and item[2] is None:
                result = self.jobs.status(item[1])
                if result['state'] == 'completed':
                    manifest = read_download(self.workspace, result['dataset_id'])
                    result['result'] = {key: manifest[key] for key in
                                        ('ticker', 'start', 'end', 'adjusted', 'observed_start', 'observed_end',
                                         'row_count', 'page_fingerprints', 'parquet_hash')}
                    result['coverage_runs'] = coverage_runs(manifest['start'], manifest['end'], result['coverage'])
                    result['result']['location'] = str(self.workspace / 'downloads/v1/datasets' /
                                                       result['dataset_id'] / 'bars.parquet')
                return self.response(start, '200 OK', result)
            if item and method == 'POST' and item[2] == 'cancel':
                self.jobs.cancel(item[1])
                return self.response(start, '202 Accepted', self.jobs.status(item[1]))
            if method == 'POST' and (path == '/api/v1/jobs' or (item and item[2] == 'resume')):
                if self.job_session is None:
                    raise JobError('CREDENTIAL_REQUIRED')
                if item:
                    _, credential = self.job_session(session_id, None)
                    job_id = self.jobs.resume(item[1], credential)
                else:
                    try:
                        size = int(env.get('CONTENT_LENGTH') or 0)
                        if not 0 < size <= 2048 or env.get('CONTENT_TYPE') != 'application/json':
                            raise ValueError()
                        body = json.loads(env['wsgi.input'].read(size))
                        if (not isinstance(body, dict) or set(body) != {'preview_id', 'idempotency_key'}
                                or not isinstance(body['preview_id'], str) or len(body['preview_id']) > 128):
                            raise ValueError()
                    except (ValueError, RecursionError):
                        raise JobError('INVALID_REQUEST') from None
                    request, credential = self.job_session(session_id, body['preview_id'])
                    job_id = self.jobs.submit(request, body['idempotency_key'], credential)
                return self.response(start, '202 Accepted', self.jobs.status(job_id))
        except JobError as exc:
            code = str(exc)
            known_errors = {
                'JOB_NOT_FOUND': ('404 Not Found', 'Job not found.'),
                'INVALID_REQUEST': ('400 Bad Request', 'Provide a valid frozen preview and idempotency key.'),
                'INVALID_PREVIEW': ('409 Conflict', 'Review the request again.'),
                'INVALID_JOB_KEY': ('400 Bad Request', 'Provide a valid idempotency key.'),
                'IDEMPOTENCY_CONFLICT': ('409 Conflict', 'This submission key belongs to a different request.'),
                'JOB_BUSY': ('409 Conflict', 'Another download is active.'),
                'CREDENTIAL_REQUIRED': ('409 Conflict', 'Reconnect before starting or resuming a job.'),
                'INVALID_JOB_STATE': ('409 Conflict', 'This action is unavailable in the current job state.'),
                'CHECKPOINT_INVALID': ('409 Conflict', 'The saved checkpoint could not be verified.'),
            }
            if code not in known_errors:
                return self.error(start, '503 Service Unavailable', 'WORKER_UNAVAILABLE', 'The job service is unavailable.')
            status, message = known_errors[code]
            return self.error(start, status, code, message)
        except DownloadError:
            return self.error(start, '409 Conflict', 'ARTIFACT_UNAVAILABLE', 'Saved dataset failed verification.')
        return self.error(start, '404 Not Found', 'NOT_FOUND', 'Resource not found.')


def main(*, container=False):
    parser = argparse.ArgumentParser(description='Start the local Drift workspace')
    parser.add_argument('--workspace-root', required=True, type=Path)
    parser.add_argument('--pilot-root', type=Path, help='Repository root containing the optional pilot data')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--fixture', action='store_true', help='Use offline synthetic reference responses')
    parser.add_argument('--fixture-slow', action='store_true', help='Simulate delayed pagination and SPY rate limits')
    parser.add_argument('--fixture-idle-seconds', type=int, default=1800)
    args = parser.parse_args()
    if args.fixture_slow and not args.fixture:
        parser.error('--fixture-slow requires --fixture')
    if not 1 <= args.fixture_idle_seconds <= 1800 or (not args.fixture and args.fixture_idle_seconds != 1800):
        parser.error('Only fixture sessions may shorten the idle timeout.')
    if not args.workspace_root.is_dir() or not 0 <= args.port <= 65535:
        parser.error('workspace root must be an existing directory and port must be between 0 and 65535')
    if args.pilot_root and not args.pilot_root.is_dir():
        parser.error('pilot root must be an existing directory')
    try:
        jobs = (JobWorker(args.workspace_root, adapter=FixtureAdapter(slow=args.fixture_slow), share_dispatch=False,
                          policy=Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1000000))
                if args.fixture else JobWorker(args.workspace_root))
    except (OSError, ValueError, sqlite3.Error):
        print('Could not open the Drift job workspace. Check permissions and other Drift processes.', file=sys.stderr)
        return 1
    app = Application(args.workspace_root.resolve(), args.pilot_root.resolve() if args.pilot_root else None,
                      args.port, jobs=jobs, fixture=args.fixture, idle_seconds=args.fixture_idle_seconds)
    app.job_session = app.job_inputs
    try:
        # Compose publishes only on host loopback. Keep Host and Origin validation on that address.
        host = '0.0.0.0' if container else '127.0.0.1'
        server = create_server(app, host=host, port=args.port, threads=4, connection_limit=32,
                               channel_timeout=15, max_request_header_size=8192, max_request_body_size=16384,
                               expose_tracebacks=False, trusted_proxy=None)
    except OSError:
        jobs.close()
        print('Could not start Drift. Check that the selected port is available.', file=sys.stderr)
        return 1
    app.authority = f'127.0.0.1:{server.effective_port}'
    print(f'Drift workspace: http://{app.authority}', flush=True)
    try:
        server.run()
    except KeyboardInterrupt:
        print('\nDrift stopped.', flush=True)
    finally:
        app.close()
        try:
            server.close()
        finally:
            jobs.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
