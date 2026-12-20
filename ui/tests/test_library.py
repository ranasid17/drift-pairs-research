"""Catalog and service checks for saved daily downloads."""
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import csv
import hashlib
import json
import sqlite3
import tempfile
import unittest
from zoneinfo import ZoneInfo
import exchange_calendars
from test_provider_adapter import ProviderTests, reference, response, module
from test_download_store import result_fixture
from catalog_fixture import seed
from ui import library
from ui.app import Application
from ui.download_store import publish_download, DownloadError, coverage_runs


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = Application(self.root, 8765)
        self.addCleanup(self.app.close)

    def request(self, path):
        headers = []
        env = {'HTTP_HOST': '127.0.0.1:8765', 'REQUEST_METHOD': 'GET', 'PATH_INFO': path.split('?')[0],
               'QUERY_STRING': path.partition('?')[2], 'wsgi.input': BytesIO()}
        body = b''.join(self.app(env, lambda status, values: headers.extend((status, dict(values)))))
        return int(headers[0][:3]), headers[1], body

    def test_empty_missing_corrupt_and_export(self):
        self.assertEqual(library.catalog(self.root)['items'], [])
        dataset_id, coverage = publish_download(self.root, result_fixture())
        self.assertEqual(coverage['missing_sessions'], ['2025-01-08'])
        self.assertEqual(len(library.bars(self.root, dataset_id)['items']), 5)
        self.assertEqual(library.catalog(self.root, ticker='AAPL')['items'][0]['id'], dataset_id)
        self.assertEqual(library.catalog(self.root, ticker='ZZZ')['items'], [])
        status, headers, data = self.request('/api/v1/datasets/' + dataset_id + '/parquet')
        self.assertEqual(status, 200)
        self.assertEqual(hashlib.sha256(data).hexdigest(), library.dataset(self.root, dataset_id)['parquet_hash'])
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertEqual(self.request('/api/v1/datasets/' + 'a'*64)[0], 404)
        self.assertEqual(self.request('/api/v1/datasets/../../etc/passwd')[0], 404)
        path = self.root / 'downloads/v1/datasets' / dataset_id / 'bars.parquet'
        path.write_bytes(b'broken')
        self.assertEqual(self.request('/api/v1/datasets/' + dataset_id + '/csv')[0], 409)
        self.assertEqual(self.request('/api/v1/datasets/' + dataset_id + '/bars')[0], 409)
        self.assertTrue(library.catalog(self.root)['items'][0]['unavailable'])

    def test_catalog_sorts_and_filters_before_paging(self):
        fixture = seed(self.root)
        ordered = [entry['id'] for entry in fixture['sorted']]
        first = library.catalog(self.root)
        second = library.catalog(self.root, cursor=first['next_cursor'])
        self.assertEqual(len(first['items']), 50)
        self.assertEqual([item['id'] for item in first['items'] + second['items']], ordered)
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(first['items'][1], {'id': fixture['unavailable'], 'ticker': 'AAPL',
                                            'unavailable': True})
        matched = library.catalog(self.root, ticker='BRK.', coverage='partial', basis='raw')
        self.assertEqual([item['id'] for item in matched['items']], ordered[-2:])
        for query in ('basis=wrong', 'coverage=wrong', 'basis=raw&basis=raw'):
            self.assertEqual(self.request('/api/v1/datasets?' + query)[0], 400)
        matched = library.catalog(self.root, ticker='BRK.')
        self.assertEqual([item['id'] for item in matched['items']], ordered[-2:])
        self.assertIsNone(matched['next_cursor'])
        filtered = library.catalog(self.root, ticker='AAPL')
        extra = library.catalog(self.root, cursor=filtered['next_cursor'], ticker='AAPL')
        self.assertEqual([item['id'] for item in filtered['items'] + extra['items']],
                         [entry['id'] for entry in fixture['sorted'] if entry['ticker'] == 'AAPL'])
        self.assertEqual(self.request('/api/v1/datasets?cursor=' + matched['items'][0]['id'] + '&ticker=AAPL')[0], 400)

    def test_coverage_runs_follow_scheduled_sessions(self):
        # Friday through Tuesday has three sessions. The weekend cannot split a gap.
        self.assertEqual(coverage_runs('2025-01-03', '2025-01-07', {
            'expected_sessions': 3, 'missing_sessions': ['2025-01-03', '2025-01-06'],
        }), [
            {'start': '2025-01-03', 'end': '2025-01-06', 'count': 2, 'missing': True},
            {'start': '2025-01-07', 'end': '2025-01-07', 'count': 1, 'missing': False},
        ])
        dataset_id, _ = publish_download(self.root, result_fixture())
        status, _, payload = self.request('/api/v1/datasets/' + dataset_id)
        self.assertEqual(status, 200)
        self.assertEqual([run['count'] for run in json.loads(payload)['coverage_runs']], [4, 1, 1])
        self.assertNotIn('coverage_runs', library.catalog(self.root)['items'][0])

    def test_failed_removal_rolls_back_and_identical_download_restores(self):
        result = result_fixture()
        dataset_id, _ = publish_download(self.root, result)
        db = sqlite3.connect(self.root / 'downloads/v1/catalog.sqlite3')
        self.addCleanup(db.close)
        db.execute("""CREATE TRIGGER interrupt AFTER DELETE ON datasets
                      BEGIN SELECT RAISE(ABORT, 'stop'); END""")
        with self.assertRaises(DownloadError):
            library.remove(self.root, dataset_id)
        self.assertEqual(library.dataset(self.root, dataset_id)['row_count'], 5)
        db.execute('DROP TRIGGER interrupt')
        library.remove(self.root, dataset_id)
        self.assertEqual(library.catalog(self.root)['items'], [])
        self.assertEqual(publish_download(self.root, result)[0], dataset_id)
        self.assertEqual(library.dataset(self.root, dataset_id)['row_count'], 5)

    def test_empty_result(self):
        dataset_id, _ = publish_download(self.root, result_fixture([]))
        self.assertEqual(library.dataset(self.root, dataset_id)['coverage']['outcome'], 'empty')
        status, headers, data = self.request('/api/v1/datasets/' + dataset_id + '/csv')
        self.assertEqual(status, 200)
        self.assertIn('drift-AAPL-raw-', headers['Content-Disposition'])
        self.assertEqual(data.decode('utf-8-sig'),
                         'session_date,open,high,low,close,volume,ticker,price_basis,dataset_id\r\n')
        self.assertEqual(library.bars(self.root, dataset_id), {'items': [], 'next_offset': None})

    def test_pagination_is_bounded_and_exact(self):
        calendar = exchange_calendars.get_calendar('XNYS', start='2025-01-01', end='2025-07-01')
        sessions = calendar.sessions_in_range('2025-01-02', '2025-06-30')
        rows = [{'t': int(datetime.combine(x.date(), datetime.min.time(), ZoneInfo('America/New_York')).timestamp()*1000),
                 'o': 100, 'h': 103, 'l': 99, 'c': 101, 'v': 1200} for x in sessions]
        client, _ = ProviderTests().client([reference(), response({'status':'OK', 'ticker':'AAPL', 'adjusted':False, 'results':rows})])
        result = client.fetch(module.DailyRequest('AAPL', date(2025,1,2), date(2025,6,30)))
        dataset_id, _ = publish_download(self.root, result)
        status, headers, data = self.request('/api/v1/datasets/' + dataset_id + '/csv')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'text/csv; charset=utf-8')
        exported = list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
        self.assertEqual([row['session_date'] for row in exported], [x.date().isoformat() for x in sessions])
        self.assertEqual(exported[-1]['close'], '101.000000000000')
        self.assertEqual(exported[-1]['dataset_id'], dataset_id)
        first = library.bars(self.root, dataset_id)
        second = library.bars(self.root, dataset_id, first['next_offset'])
        self.assertEqual(len(first['items']), 100)
        self.assertEqual(len(first['items']) + len(second['items']), len(rows))
        self.assertEqual(first['items'][-1]['session_date'] < second['items'][0]['session_date'], True)
        self.assertEqual(self.request('/api/v1/datasets/' + dataset_id + '/bars?offset=-1')[0], 400)
        path = '/api/v1/datasets/' + dataset_id + '/bars'
        status, _, payload = self.request(path + '?view=full')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(payload), {'items': first['items'] + second['items'], 'next_offset': None})
        self.assertEqual(self.request(path + '?view=full&offset=100')[0], 400)

if __name__ == '__main__': unittest.main()
