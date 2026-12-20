"""Offline U07 service, credential, and request-contract checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ui.app import Application
from ui.connection import FixtureAdapter
from ui.jobs import JobError
from jobs_demo import fixture_worker, bars
from test_provider_adapter import FakeAdapter, reference

CANARY = 'synthetic-session-secret-7954'
PREVIEW = {'ticker': ' spy ', 'start': '2025-01-02', 'end': '2025-01-31'}


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 0
        self.start()

    def start(self, **options):
        self.app = Application(self.root, None, 8765, fixture=True, clock=lambda: self.now, **options)
        self.addCleanup(self.app.close)
        self.cookie = self.csrf = ''
        self.bootstrap()

    def call(self, path, data=None, **overrides):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        env = dict(PATH_INFO='/api/v1/' + path, HTTP_HOST=self.app.authority,
                   REQUEST_METHOD='GET' if data is None else 'POST',
                   HTTP_ORIGIN='http://' + self.app.authority, HTTP_COOKIE=self.cookie,
                   HTTP_X_CSRF_TOKEN=self.csrf, CONTENT_LENGTH=str(len(body)), CONTENT_TYPE='application/json')
        env['wsgi.input'] = BytesIO(body)
        env.update(overrides)
        headers = []
        response = b''.join(self.app(env, lambda status, values: headers.extend([status, dict(values)])))
        self.assertNotIn(CANARY.encode(), response)
        self.assertNotIn(CANARY, str(headers))
        self.assertEqual(headers[1]['Cache-Control'], 'no-store')
        if path == 'session/bootstrap' and 'Set-Cookie' in headers[1]:
            self.cookie = headers[1]['Set-Cookie'].split(';')[0]
        return int(headers[0][:3]), json.loads(response)

    def bootstrap(self):
        status, info = self.call('session/bootstrap')
        self.assertEqual(status, 200)
        self.csrf = info['csrf_token']
        return info

    def connect(self, key='demo-connect'):
        return self.call('session/connect', {'api_key': key})

    def preview(self, **changes):
        return self.call('downloads/preview', dict(PREVIEW, **changes))

    def test_key_errors_and_fixture_limits(self):
        for key, status in [('', 422), ('a b c d e', 422), (None, 422), ('x'*513, 422),
                            (CANARY, 401), ('demo-denied', 403), ('demo-limit', 429), ('demo-offline', 503)]:
            with self.subTest(key_type=type(key), status=status):
                self.assertEqual(self.connect(key)[0], status)
                self.assertFalse(self.bootstrap()['connected'])
        self.assertEqual(self.preview()[0], 409)

    def test_session_refresh_disconnect_reconnect_restart(self):
        self.assertEqual(self.connect(), (200, {'connected': True, 'access': 'limited_check'}))
        self.assertTrue(self.bootstrap()['connected'])
        old = self.app.session['connection']
        identifier = self.preview()[1]['preview_id']
        self.assertEqual(self.call('session/disconnect', {})[0], 200)
        self.assertIsNone(old.credential)
        self.assertEqual(self.preview()[0], 403)
        self.bootstrap()
        self.connect()
        with self.assertRaisesRegex(JobError, 'INVALID_PREVIEW'):
            self.app.job_inputs(self.app.session['id'], identifier)
        self.app.close()
        self.start()
        self.assertFalse(self.bootstrap()['connected'])

    def test_expiry_uses_idle_time_and_clears_key(self):
        self.connect()
        active = self.app.session['connection']
        self.now = 1799
        self.assertTrue(self.call('session/status')[1]['connected'])
        self.now = 1800
        self.assertEqual(self.call('session/status')[0], 403)
        self.assertIsNone(active.credential)
        self.assertFalse(self.bootstrap()['connected'])

    def test_ticker_rules_and_instrument_identity(self):
        self.connect()
        for ticker, code in [('', 422), ('../XOM', 422), ('BRK.B', 200), ('AAPL', 200),
                             ('XXX', 404), ('TEST', 422), ('spy', 200), ('NVDA', 200)]:
            with self.subTest(ticker=ticker):
                status, result = self.call('instruments/resolve', {'ticker': ticker})
                self.assertEqual(status, code)
                if status == 200:
                    self.assertEqual(result['ticker'], ticker.upper())
                    self.assertEqual(result['type'], 'ETF' if ticker == 'spy' else 'Common stock')

    def test_dates_and_convention(self):
        self.connect()
        for start, end, expected in [
            ('2025-01-02', '2025-01-02', 200), ('2020-02-29', '2025-02-28', 200),
            ('2020-02-29', '2025-03-01', 422), ('2025-02-29', '2025-04-01', 422),
            ('20250102', '2025-01-03', 422), ('2025-01-03', '2025-01-02', 422),
            ('2025-01-01', '9999-12-31', 422), ('', '', 422), (None, '2024-01-03', 422)]:
            with self.subTest(start=start, end=end):
                status, result = self.preview(start=start, end=end)
                self.assertEqual(status, expected)
                if status == 200:
                    self.assertEqual((result['start'], result['end']), (start, end))
                    self.assertFalse(result['adjusted'])
                    self.assertEqual(result['frequency'], 'day')

    def test_preview_binding_expiry_and_credential_replacement(self):
        self.connect()
        sid = self.app.session['id']
        token = self.preview()[1]['preview_id']
        request, credential = self.app.job_inputs(sid, token)
        self.assertEqual(request.ticker, 'SPY')
        self.assertEqual(request.start, date(2025, 1, 2))
        with self.assertRaises(JobError):
            self.app.job_inputs('other', token)
        with self.assertRaises(JobError):
            self.app.job_inputs(sid, token + 'x')
        self.preview(ticker='NVDA')
        with self.assertRaises(JobError):
            self.app.job_inputs(sid, token)
        token = self.preview()[1]['preview_id']
        self.now += 600
        with self.assertRaises(JobError):
            self.app.job_inputs(sid, token)
        token = self.preview()[1]['preview_id']
        self.connect()
        with self.assertRaises(JobError):
            self.app.job_inputs(sid, token)

    def test_boundary_and_malformed_requests(self):
        for env, expected in [({'HTTP_HOST': 'bad'}, 400), ({'HTTP_ORIGIN': 'https://other'}, 403),
                              ({'HTTP_X_CSRF_TOKEN': ''}, 403), ({'HTTP_COOKIE': ''}, 403),
                              ({'CONTENT_TYPE': 'text/plain'}, 400), ({'QUERY_STRING': 'x=y'}, 400)]:
            self.assertEqual(self.call('session/connect', {'api_key': CANARY}, **env)[0], expected)
        for data in [b'{', b'[]', b'{"api_key":"a","api_key":"b"}', b'x'*2049, {'extra': True}]:
            self.assertEqual(self.call('session/connect', data)[0], 400)
        self.connect()
        self.assertEqual(self.preview(adjusted='true')[0], 422)
        self.assertIs(self.preview(adjusted=True)[1]['adjusted'], True)

    def test_production_policy_canary_and_shared_ledger(self):
        self.app.fixture = False
        with (patch('ui.connection.FixtureAdapter', side_effect=AssertionError()),
              patch('drift_data.provider.http.HTTPSAdapter.send', return_value=reference(name=CANARY)) as send):
            self.assertEqual(self.connect(CANARY)[0], 200)
            self.assertEqual(self.preview(ticker='AAPL')[0], 200)
            self.assertEqual(self.preview()[0], 429)
            self.assertEqual(send.call_count, 1)
            self.assertNotIn(CANARY, send.call_args.args[0])
            self.assertLessEqual(send.call_args.kwargs['budget'], 10)
        for path in self.root.rglob('*'):
            if path.is_file():
                self.assertNotIn(CANARY.encode(), path.read_bytes())

    def test_fixture_no_network_and_no_environment_fallback(self):
        with (patch('drift_data.provider.http.HTTPSAdapter.send', side_effect=AssertionError()),
              patch.dict('os.environ', {'POLYGON_API_KEY': 'demo-connect'})):
            self.assertEqual(self.connect('')[0], 422)
            self.assertEqual(self.connect()[0], 200)
            self.assertEqual(self.preview()[0], 200)
            self.assertFalse((self.root / 'provider_dispatch.json').exists())

    def test_concurrent_connect_and_late_response(self):
        for action in ['disconnect', 'close', 'expire']:
            self.app.close()
            self.start()
            entered, release = threading.Event(), threading.Event()
            original = FixtureAdapter.send

            def delayed(adapter, *args, **kwargs):
                entered.set()
                release.wait(5)
                return original(adapter, *args, **kwargs)

            with patch.object(FixtureAdapter, 'send', delayed), ThreadPoolExecutor(1) as pool:
                pending = pool.submit(self.connect)
                try:
                    self.assertTrue(entered.wait(3))
                    self.assertEqual(self.connect()[0], 409)
                    if action == 'disconnect':
                        self.assertEqual(self.call('session/disconnect', {})[1]['state'], 'disconnecting')
                        self.bootstrap()
                    elif action == 'expire':
                        self.now += 1801
                    else:
                        self.app.close()
                finally:
                    release.set()
                self.assertEqual(pending.result()[0], 403)
                self.assertFalse(self.app.session and self.app.session['connection'].credential)

    def test_worker_handoff_uses_frozen_preview_only(self):
        self.app.close()
        with fixture_worker(self.root, FakeAdapter([reference(), bars(2)])) as worker:
            self.start(jobs=worker)
            self.connect()
            token = self.preview(ticker='AAPL')[1]['preview_id']
            body = {'preview_id': token, 'idempotency_key': 'synthetic-handoff-token'}
            self.assertEqual(self.call('jobs', body)[0], 409)
            self.app.job_session = self.app.job_inputs
            self.assertEqual(self.call('jobs', dict(body, ticker='SPY'))[0], 400)
            status, result = self.call('jobs', body)
            self.assertEqual(status, 202)
            self.assertEqual(self.call('jobs/' + result['job_id'])[0], 200)
            self.call('session/disconnect', {})
            self.assertIsNone(self.app.session)
