"""Exercise production page scripts with the runner's headless Chrome."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server, WSGIServer

from ui.app import Application


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


CHROME = shutil.which('google-chrome') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'


@unittest.skipUnless(Path(CHROME).exists(), 'Chrome required for browser walkthrough')
class ExampleTest(unittest.TestCase):
    def walk(self, root, script):
        app = Application(root, 0)
        def serve(env, start):
            if env['PATH_INFO'] != '/':
                # This test needs only fixed resources and the offline example API.
                paths = ('/workspace.css', '/coverage.js', '/connection.js', '/library.js',
                         '/options.js', '/imports.js', '/api/v1/session/bootstrap',
                         '/api/v1/imports/example', '/api/v1/imports/list',
                         '/api/v1/datasets', '/api/v1/options/library', '/api/v1/jobs')
                for allowed in paths:
                    if env['PATH_INFO'] == allowed:
                        # Dispatch a fixed route without forwarding the original WSGI environment.
                        request = {
                            'PATH_INFO': allowed,
                            'REQUEST_METHOD': env['REQUEST_METHOD'],
                            'HTTP_HOST': env.get('HTTP_HOST', ''),
                            'HTTP_ORIGIN': env.get('HTTP_ORIGIN', ''),
                            'HTTP_COOKIE': env.get('HTTP_COOKIE', ''),
                            'HTTP_X_CSRF_TOKEN': env.get('HTTP_X_CSRF_TOKEN', ''),
                        }
                        return app(request, start)
                start('404 Not Found', [('Content-Length', '0')])
                return [b'']
            page = (Path(__file__).parents[1] / 'index.html').read_bytes()
            start('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
            return [page + ('<script>' + script + '</script>').encode()]

        server = make_server('127.0.0.1', 0, serve, server_class=LocalServer)
        app.authority = '127.0.0.1:' + str(server.server_port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as profile, patch('socket.create_connection', side_effect=AssertionError):
                result = subprocess.run([CHROME, '--headless', '--no-first-run', '--disable-background-networking',
                    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--user-data-dir='+profile,
                    '--virtual-time-budget=5000', '--dump-dom', 'http://'+app.authority+'/#import'],
                    capture_output=True, text=True, check=True, timeout=30)
                return result.stdout
        finally:
            app.close()
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = self.walk(root, """
              function launch() {
                if (!$('open-example').disabled) $('open-example').click();
                else setTimeout(launch, 25);
              }
              launch();
            """)
            self.assertTrue('6 successful requests · 1 empty · 1 denied · 1 interrupted' in first)
            second = self.walk(root, "location.hash = '#saved';")
            for name in ('A', 'B', 'PRICES ONLY'):
                self.assertTrue('SYNTHETIC ' + name + ' · ' in second)
