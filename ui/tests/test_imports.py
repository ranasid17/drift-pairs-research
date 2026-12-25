from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from ui.app import Application
from ui.imports import upload as read_upload


class ServiceImports(unittest.TestCase):
    def test_csv_upload_checks_combined_size_before_reading(self):
        limit = 12 * 1024 * 1024
        listings = Path('docs/examples/option-listings.csv').read_bytes()
        prices = Path('docs/examples/option-prices.csv').read_bytes().ljust(limit-len(listings), b'\n')
        stream = BytesIO(prices + listings)
        env = {'CONTENT_TYPE': 'application/octet-stream', 'HTTP_X_IMPORT_KIND': 'csv',
               'HTTP_X_PRICE_BYTES': str(len(prices)), 'CONTENT_LENGTH': str(limit),
               'wsgi.input': stream}
        self.assertEqual(read_upload(env), {'prices': prices, 'listings': listings})
        stream.seek(0)
        env['CONTENT_LENGTH'] = str(limit+1)
        with self.assertRaises(ValueError):
            read_upload(env)
        self.assertEqual(stream.tell(), 0)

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
            env['HTTP_X_IMPORT_KIND'] = 'bundle'
            self.assertIn('error', upload(b'invalid'))
