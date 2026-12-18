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
    def __init__(self, workspace, pilot_root, port, *, jobs=None, job_session=None):
        self.workspace = workspace
        self.pilot_root = pilot_root
        self.authority = f'127.0.0.1:{port}'
        self.session = None
        self.lock = threading.Lock()
        self.jobs = jobs
        self.job_session = job_session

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
            now = time.monotonic()
            if self.session and now - self.session['last'] >= 1800:
                if self.jobs:
                    self.jobs.cancel_active()
                self.session = None
            valid = bool(self.session and hmac.compare_digest(session_id, self.session['id']))
            if valid:
                self.session['last'] = now
            if method == 'GET' and path == '/api/v1/session/bootstrap':
                if not valid:
                    if self.session:
                        return self.error(start, '409 Conflict', 'SESSION_BUSY', 'Another session is active.')
                    self.session = {'id': secrets.token_urlsafe(32), 'csrf': secrets.token_urlsafe(32), 'last': now}
                return self.response(start, '200 OK', {'csrf_token': self.session['csrf']},
                                     [('Set-Cookie', f"drift_session={self.session['id']}; Path=/; HttpOnly; SameSite=Strict")])
            if method not in ('GET', 'HEAD'):
                token = env.get('HTTP_X_CSRF_TOKEN', '')
                if not valid or not hmac.compare_digest(token, self.session['csrf']):
                    return self.error(start, '403 Forbidden', 'INVALID_SESSION', 'Session verification failed.')
                if method == 'POST' and path == '/api/v1/session/disconnect':
                    disconnecting = self.jobs and self.jobs.cancel_active()
                    self.session = None
                    return self.response(start, '200 OK',
                                         {'state': 'disconnecting' if disconnecting else 'disconnected'},
                                         [('Set-Cookie', 'drift_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')])
            if self.jobs and (path == '/api/v1/jobs' or path.startswith('/api/v1/jobs/')):
                if not valid:
                    return self.error(start, '403 Forbidden', 'INVALID_SESSION', 'Session verification failed.')
                return self.handle_job(env, start, method, path, session_id)
        if method != 'GET':
            return self.error(start, '405 Method Not Allowed', 'METHOD_NOT_ALLOWED', 'Method not allowed.')
        if path == '/':
            data = (UI_ROOT / 'index.html').read_bytes()
            start('200 OK', [('Content-Type', 'text/html; charset=utf-8'), ('Content-Length', str(len(data))),
                             ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')])
            return [data]
        if path == '/health':
            return self.response(start, '200 OK', {'status': 'ok'})
        if path == '/api/v1/datasets':
            return self.response(start, '200 OK', {'items': [], 'next_cursor': None})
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

    def handle_job(self, env, start, method, path, session_id):
        item = re.fullmatch(r'/api/v1/jobs/([a-f0-9]{32})(?:/(cancel|resume))?', path)
        try:
            if item and method == 'GET' and item[2] is None:
                return self.response(start, '200 OK', self.jobs.status(item[1]))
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
        return self.error(start, '404 Not Found', 'NOT_FOUND', 'Resource not found.')


def main():
    parser = argparse.ArgumentParser(description='Start the local Drift workspace')
    parser.add_argument('--workspace-root', required=True, type=Path)
    parser.add_argument('--pilot-root', type=Path, help='Repository root containing the optional pilot data')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    if not args.workspace_root.is_dir() or not 0 <= args.port <= 65535:
        parser.error('workspace root must be an existing directory and port must be between 0 and 65535')
    if args.pilot_root and not args.pilot_root.is_dir():
        parser.error('pilot root must be an existing directory')
    try:
        jobs = JobWorker(args.workspace_root)
    except (OSError, ValueError, sqlite3.Error):
        print('Could not open the Drift job workspace. Check permissions and other Drift processes.', file=sys.stderr)
        return 1
    app = Application(args.workspace_root.resolve(), args.pilot_root.resolve() if args.pilot_root else None,
                      args.port, jobs=jobs)
    try:
        server = create_server(app, host='127.0.0.1', port=args.port, threads=4, connection_limit=32,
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
        try:
            server.close()
        finally:
            jobs.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
