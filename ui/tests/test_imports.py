from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from ui.app import Application


class ServiceImports(unittest.TestCase):
    def test_stale_confirmation_and_bad_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Application(Path(tmp), 8765)
            self.addCleanup(app.close)
            env = dict(HTTP_HOST=app.authority, REQUEST_METHOD='GET', PATH_INFO='/api/v1/session/bootstrap')
            def call():
                headers = []
                body = app(env, lambda status, fields: headers.extend(fields))
                return json.loads(body[0]), dict(headers)
            session, headers = call()
            env.update(HTTP_COOKIE=headers['Set-Cookie'].split(';')[0], HTTP_ORIGIN='http://'+app.authority,
                       REQUEST_METHOD='POST', CONTENT_TYPE='application/octet-stream', HTTP_X_IMPORT_KIND='csv',
                       PATH_INFO='/api/v1/imports/preview')
            data = Path('docs/examples/option-prices.csv').read_bytes()
            def upload(content):
                env['wsgi.input'] = BytesIO(content)
                env['CONTENT_LENGTH'] = str(len(content))
                return call()[0]
            self.assertEqual(upload(data)['error']['code'], 'INVALID_SESSION')
            env['HTTP_X_CSRF_TOKEN'] = session['csrf_token']
            info = upload(data)
            env.update(PATH_INFO='/api/v1/imports/save', HTTP_X_REVIEW=info['review'], HTTP_X_EXPIRES=str(info['expires']))
            self.assertEqual(upload(data+b'\n')['error']['code'], 'STALE')
            self.assertEqual(upload(data)['id'], info['id'])
            self.assertEqual(upload(data)['id'], info['id'])
            env['PATH_INFO'] = '/api/v1/imports/preview'
            self.assertIn('error', upload(b'x' * (12*1024*1024+1)))
            env['HTTP_X_IMPORT_KIND'] = 'bundle'
            self.assertIn('error', upload(b'invalid'))
