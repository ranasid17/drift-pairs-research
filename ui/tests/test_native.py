"""Use a throwaway home for every launcher child, including failed starts."""
from http.client import HTTPConnection
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest


class NativeProcess:
    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix='OMK 私 ')
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.library = self.home / 'Library/Application Support/OpenMarketKit'

    def start(self):
        tests = Path(__file__).resolve().parent
        spy = self.home / 'network-spy'
        env = dict(os.environ, HOME=str(self.home), DRIFT_NETWORK_SPY=str(spy),
                   PYTHONPATH=str(tests) + os.pathsep + os.environ.get('PYTHONPATH', ''))
        child = subprocess.Popen([sys.executable, '-m', 'ui.native'], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 cwd=tests.parents[1], env=env)
        self.addCleanup(lambda: self.assertFalse(spy.exists()))
        self.addCleanup(child.__exit__, None, None, None)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        self.assertTrue(select.select([child.stdout], [], [], 30)[0], 'Startup timed out')
        return child


class NativeServiceTests(NativeProcess, unittest.TestCase):
    def test_ready_only_after_binding_and_both_stop_paths(self):
        for command in (b'QUIT\n', b''):
            with self.subTest(command=command):
                child = self.start()
                ready = child.stdout.readline()
                self.assertRegex(ready, rb'^READY http://127\.0\.0\.1:[1-9][0-9]{0,4}\n$')
                client = HTTPConnection('127.0.0.1', int(ready.rsplit(b':', 1)[1]), timeout=5)
                self.addCleanup(client.close)
                for path, headers, expected in (
                    ('/health', {}, 200), ('/health', {'Host': 'invalid.example'}, 400),
                    ('/health', {'Origin': 'https://invalid.example'}, 403),
                    ('/api/v1/session/bootstrap', {}, 200),
                ):
                    client.request('GET', path, headers=headers)
                    response = client.getresponse()
                    response.read()
                    self.assertEqual(response.status, expected)
                self.assertTrue(response.getheader('Set-Cookie').startswith('omk_native_session='))
                client.request('POST', '/api/v1/session/disconnect',
                               headers={'Origin': f'http://127.0.0.1:{client.port}'})
                self.assertEqual(client.getresponse().status, 403)
                out, errors = child.communicate(command, timeout=10)
                self.assertEqual((child.returncode, out, errors), (0, b'', b''))

    def test_rejects_redirected_directory_without_leaking_home(self):
        self.library.parent.mkdir(parents=True)
        self.library.symlink_to(self.home)
        child = self.start()
        out, errors = child.communicate(timeout=10)
        self.assertEqual((child.returncode, out), (1, b''))
        self.assertNotIn(bytes(self.home), errors)
        self.assertIn(b'permissions', errors)
        self.assertFalse((self.home / 'downloads').exists())
