"""Integration checks for the local service boundary."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]


class ServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory()
        cls.pilot = Path(cls.workspace.name) / 'configs/data/normalizations/2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f/daily_prices.parquet'
        cls.pilot.parent.mkdir(parents=True)
        pq.write_table(pa.table({'instrument_id': ['XOM'], 'session_date': [date(2025, 1, 2)], 'open': [1.0], 'high': [2.0], 'low': [1.0], 'close': [2.0], 'volume': [10], 'close_valid': [True]}), cls.pilot)
        environment = os.environ.copy()
        environment['DRIFT_NETWORK_SPY'] = str(Path(cls.workspace.name) / 'network-spy')
        environment['PYTHONPATH'] = str(ROOT / 'ui/tests') + os.pathsep + environment.get('PYTHONPATH', '')
        cls.process = subprocess.Popen([sys.executable, str(ROOT / 'ui/app.py'), '--workspace-root',
                                        cls.workspace.name, '--pilot-root', cls.workspace.name, '--port', '0'], stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True, env=environment)
        line = cls.process.stdout.readline().strip()
        if not line.startswith('Drift workspace: http://127.0.0.1:'):
            raise RuntimeError('Service failed to start: ' + line + cls.process.stderr.read())
        cls.port = int(line.rsplit(':', 1)[1])
        cls.host = f'127.0.0.1:{cls.port}'

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        cls.process.wait(timeout=10)
        errors = cls.process.stderr.read()
        if (Path(cls.workspace.name) / 'network-spy').exists():
            raise AssertionError('External network attempt detected')
        if 'External connection attempted' in errors or 'External DNS lookup attempted' in errors:
            raise AssertionError(errors)
        cls.process.stdout.close()
        cls.process.stderr.close()
        cls.workspace.cleanup()

    def request(self, method, path, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        body = response.read()
        result = response.status, dict(response.getheaders()), body
        conn.close()
        return result

    def test_boundary_and_session(self):
        status, headers, body = self.request('GET', '/api/v1/session/bootstrap')
        self.assertEqual(status, 200)
        csrf = json.loads(body)['csrf_token']
        cookie = headers['Set-Cookie'].split(';')[0]
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        self.assertEqual(headers['Cache-Control'], 'no-store')
        status, _, body = self.request('GET', '/api/v1/session/bootstrap', {'Cookie': cookie})
        self.assertEqual(json.loads(body)['csrf_token'], csrf)
        self.assertEqual(self.request('GET', '/health', {'Host': 'evil.example'})[0], 400)
        self.assertEqual(self.request('POST', '/api/v1/session/disconnect', {'Cookie': cookie, 'Origin': 'http://evil.example', 'X-CSRF-Token': csrf})[0], 403)
        self.assertEqual(self.request('POST', '/api/v1/session/disconnect', {'Cookie': cookie, 'Origin': 'http://' + self.host})[0], 403)
        self.assertEqual(self.request('POST', '/api/v1/session/disconnect', {'Cookie': cookie, 'Origin': 'http://' + self.host, 'X-CSRF-Token': csrf})[0], 200)
        self.assertEqual(self.request('POST', '/api/v1/session/disconnect', {'Cookie': cookie, 'Origin': 'http://' + self.host, 'X-CSRF-Token': csrf})[0], 403)

    def test_routes_and_traversal(self):
        self.assertEqual(self.request('GET', '/')[0], 200)
        self.assertEqual(json.loads(self.request('GET', '/api/v1/datasets')[2]), {'items': [], 'next_cursor': None})
        for path in ['/../AGENTS.md', '/%2e%2e/AGENTS.md', '/ui/app.py', '/api/v1/session/connect']:
            self.assertEqual(self.request('GET', path)[0], 404)
        status, _, body = self.request('GET', '/api/v1/pilot/2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f/bars?symbol=XOM')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['rows'][0]['session_date'], '2025-01-02')
        self.assertNotIn(self.workspace.name.encode(), body)
        self.assertNotIn(b'Traceback', body)
        self.pilot.unlink()
        self.pilot.symlink_to('/etc/passwd')
        try:
            status, _, body = self.request('GET', '/api/v1/pilot/2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f/bars?symbol=XOM')
            self.assertEqual(status, 404)
            self.assertNotIn(b'/etc/passwd', body)
        finally:
            self.pilot.unlink()


class BoundaryUnitTest(unittest.TestCase):
    def test_split_adjustment_and_unknown_coverage(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('drift_ui_app_split', ROOT / 'ui/app.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        dates = [date(2025, 12, 4), date(2025, 12, 5)]
        rows = [{'session_date': day, 'open': None, 'high': None, 'low': None,
                 'close': Decimal(value), 'volume': 10} for day, value in zip(dates, ['92.22', '45.92'])]
        transitions = [{'session_date': dates[0], 'split_factor': Decimal('1')},
                       {'session_date': dates[1], 'split_factor': Decimal('2')}]
        module.adjust_split_prices(rows, transitions)
        self.assertEqual([row['close'] for row in rows], [Decimal('46.11'), Decimal('45.92')])
        self.assertEqual([row['volume'] for row in rows], [10, 10])
        transitions[1]['split_factor'] = None
        with self.assertRaises(ValueError):
            module.adjust_split_prices(rows, transitions)
        with self.assertRaises(ValueError):
            module.adjust_split_prices(rows, transitions[:1])

    def test_internal_error_is_sanitized(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('drift_ui_app', ROOT / 'ui/app.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        app = module.Application(Path('/private/path'), None, 8765)
        app.handle = lambda *args: (_ for _ in ()).throw(RuntimeError('/private/path secret'))
        response = {}
        def start(status, headers):
            response['status'] = status
        body = b''.join(app({}, start))
        self.assertEqual(response['status'], '500 Internal Server Error')
        self.assertNotIn(b'/private/path', body)
        self.assertNotIn(b'secret', body)


if __name__ == '__main__':
    unittest.main()
