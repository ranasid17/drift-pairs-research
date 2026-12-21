"""Exercise preview, job execution and catalog readback without network."""
from datetime import date
from pathlib import Path
import time
import unittest
from unittest.mock import patch
import pyarrow.parquet as pq
from drift_data.provider.http import Response
from drift_data.provider.transport import Policy
from ui import library
from ui.connection import FixtureAdapter
from ui.jobs import JobWorker
from test_connection import ConnectionTests


class DownloadFlowTests(ConnectionTests):
    def test_historical_discovery_requires_complete_sessions(self):
        self.connect()
        query = dict(symbol='XLE', start='2025-12-02', end='2025-12-03')
        requests = self.call('options/schedule', query)[1]['requests']
        chains = [self.call('options/discover', item)[1] for item in requests]
        filters = dict(query, expiries=['2026-01-16'], low='90', high='90', right='both')
        self.assertEqual(self.call('options/preview', dict(filters, chains=[chains[1]['snapshot']]))[0], 422)
        status, preview = self.call('options/preview', dict(filters, chains=[c['snapshot'] for c in chains]))
        self.assertEqual(status, 200)
        self.assertEqual(preview['requests'], 2)
        self.assertEqual({task['session'] for task in preview['tasks']}, {'2025-12-03'})

    def test_options_preview_recovery_and_offline_history(self):
        request = dict(symbol='XLE', session='2025-12-04', expiry='2025-12-19')
        self.assertEqual(self.call('options/discover', request)[0], 409)
        self.connect()
        self.assertEqual(self.call('options/discover', request, HTTP_X_CSRF_TOKEN='')[0], 403)
        self.assertEqual(self.call('options/discover', dict(request, symbol='../NVDA'))[0], 422)
        with patch('drift_data.provider.http.HTTPSAdapter.send', side_effect=AssertionError()):
            status, chain = self.call('options/discover', request)
            self.assertEqual(status, 200)
            filters = dict(chains=[chain['snapshot']], low='999', high='', right='call')
            self.assertEqual(self.call('options/preview', filters)[0], 422)
            status, preview = self.call('options/preview', dict(filters, low='92'))
            self.assertEqual(status, 200)
            self.assertEqual(preview['requests'], 1)
            self.assertEqual(self.call('options/start', {'plan': '0'*64})[0], 422)
            payload = {'plan': preview['plan']}
            status, job = self.call('options/start', payload)
            self.assertEqual(status, 200)
            self.assertEqual(self.call('options/start', payload)[0], 422)
            self.assertEqual(self.call('options/library')[1]['items'][0]['status'], 'paused')
            self.assertEqual(self.call('options/step', {'job': job['job']})[1]['status'], 'complete')
        self.call('session/disconnect', {})
        status, item = self.call('options/' + job['job'])
        self.assertEqual(status, 200)
        self.assertEqual(item['bars'], 1)
        self.assertEqual(item['history'][0]['strike'], '92')
        self.assertEqual(self.call('options/../config')[0], 422)
        self.assertEqual(self.call('datasets')[1]['items'], [])

    def test_empty_options_listings_are_distinct_from_strike_filters(self):
        self.connect()
        empty = Response(200, {}, b'{"status":"OK","results":[]}')
        with patch.object(FixtureAdapter, 'send', return_value=empty):
            status, chain = self.call('options/discover',
                                     dict(symbol='XOM', session='2026-11-18', expiry='2027-01-07'))
        self.assertEqual(status, 200)
        status, result = self.call('options/preview',
                                  dict(chains=[chain['snapshot']], right='both', low='', high=''))
        self.assertEqual(status, 422)
        self.assertEqual(result['error']['code'], 'NO_LISTINGS')
        self.assertIn('2027-01-07', result['error']['message'])
        self.assertIn('1 session and expiration checks', result['error']['message'])

    def test_provider_outcomes_do_not_publish_incomplete_data(self):
        import json
        responses = {
            'denied': Response(403, {}, b'{}'),
            'empty': Response(200, {}, b'{"status":"OK","ticker":"NVDA","adjusted":false,"results":[]}'),
            'malformed': Response(200, {}, b'not json'),
            'incomplete': Response(200, {}, json.dumps({
                'status': 'OK', 'ticker': 'NVDA', 'adjusted': False,
                'results': [{'t': 1735794000000, 'o': 100, 'h': 103, 'l': 99, 'c': 101, 'v': 1200}],
                'next_url': 'https://example.com/unsafe'
            }).encode())
        }
        for name, response in responses.items():
            with self.subTest(name=name):
                class Adapter(FixtureAdapter):
                    def send(self, url, headers, **options):
                        if '/v2/aggs/' in url:
                            return response
                        return super().send(url, headers, **options)
                self.app.close()
                with JobWorker(self.root, adapter=Adapter(), share_dispatch=False,
                               policy=Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1000000)) as worker:
                    self.start(jobs=worker)
                    self.app.job_session = self.app.job_inputs
                    self.connect()
                    token = self.preview(ticker='NVDA', start='2025-01-02', end='2025-01-10')[1]['preview_id']
                    _, job = self.call('jobs', {'preview_id': token, 'idempotency_key': 'outcome-token-' + name})
                    for _ in range(500):
                        _, result = self.call('jobs/' + job['job_id'])
                        if result['state'] in ('completed', 'failed'):
                            break
                        time.sleep(.01)
                    if name == 'empty':
                        self.assertEqual(result['state'], 'completed', result)
                        self.assertEqual(result['coverage']['outcome'], 'empty')
                    else:
                        self.assertEqual(result['state'], 'failed', result)
                        self.assertIsNone(result['dataset_id'])

    def test_raw_and_adjusted_downloads_coexist(self):
        self.app.close()
        policy = Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1000000)
        with JobWorker(self.root, adapter=FixtureAdapter(), share_dispatch=False, policy=policy) as worker:
            self.start(jobs=worker)
            self.app.job_session = self.app.job_inputs
            self.connect()
            dataset_ids = set()
            for adjusted in (False, True):
                status, preview = self.preview(ticker='NVDA', adjusted=adjusted)
                self.assertEqual(status, 200)
                self.assertIs(preview['adjusted'], adjusted)
                status, job = self.call('jobs', {'preview_id': preview['preview_id'],
                                                'idempotency_key': f'fixture-basis-{adjusted}'})
                self.assertEqual(status, 202)
                for _ in range(500):
                    _, result = self.call('jobs/' + job['job_id'])
                    if result['state'] in ('completed', 'failed'):
                        break
                    time.sleep(.01)
                self.assertEqual(result['state'], 'completed', result)
                self.assertIs(result['request']['adjusted'], adjusted)
                self.assertIs(result['result']['adjusted'], adjusted)
                dataset_ids.add(result['dataset_id'])
                schema = pq.read_schema(result['result']['location'])
                expected = b'split-adjusted' if adjusted else None
                self.assertEqual((schema.metadata or {}).get(b'drift.price_basis'), expected)
            self.call('session/disconnect', {})
            _, catalog = self.call('datasets')
            self.assertEqual(len(dataset_ids), 2)
            self.assertEqual({item['id'] for item in catalog['items']}, dataset_ids)
            self.assertEqual({item['adjusted'] for item in catalog['items']}, {False, True})
            adjusted_id = result['dataset_id']
            filtered = library.catalog(self.root, ticker='NV', basis='split-adjusted')['items']
            self.assertEqual([item['id'] for item in filtered], [adjusted_id])
            csv = library.csv_export(self.root, filtered[0]).decode('utf-8-sig')
            self.assertIn(',NVDA,split-adjusted,' + adjusted_id, csv)
            self.bootstrap()
            path = 'datasets/' + adjusted_id
            delete = dict(REQUEST_METHOD='DELETE', HTTP_X_CONFIRM_DATASET=adjusted_id)
            self.assertEqual(self.call(path, **delete, HTTP_X_CSRF_TOKEN='')[0], 403)
            self.assertEqual(self.call(path, **delete, HTTP_ORIGIN='http://other')[0], 403)
            self.assertEqual(self.call(path, REQUEST_METHOD='DELETE')[0], 400)
            self.assertEqual(self.call(path, **delete)[0], 200)
            self.assertEqual(self.call(path, **delete)[0], 404)
            self.assertTrue(self.call('jobs/' + job['job_id'])[1]['removed'])
            self.app.close()
            self.start()
            for suffix in ('', '/bars', '/csv', '/parquet'):
                self.assertEqual(self.call(path + suffix)[0], 404)
            remaining = self.call('datasets')[1]['items']
            self.assertEqual([item['id'] for item in remaining], list(dataset_ids - {adjusted_id}))
            self.assertFalse(remaining[0]['adjusted'])
            self.assertTrue(Path(result['result']['location']).is_file())

    def test_fixture_download_and_verified_parquet(self):
        self.app.close()
        with JobWorker(self.root, adapter=FixtureAdapter(), share_dispatch=False,
                       policy=Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1000000)) as worker:
            self.start(jobs=worker)
            self.app.job_session = self.app.job_inputs
            self.connect()
            token = self.preview(ticker='NVDA', start='2025-01-02', end='2025-01-10')[1]['preview_id']
            status, job = self.call('jobs', {'preview_id': token, 'idempotency_key': 'fixture-flow-token-1'})
            self.assertEqual(status, 202)
            for _ in range(500):
                status, result = self.call('jobs/' + job['job_id'])
                if result['state'] in ('completed', 'failed'):
                    break
                time.sleep(.01)
            self.assertEqual(result['state'], 'completed', result)
            self.assertEqual(result['result']['ticker'], 'NVDA')
            lookup = {'HTTP_X_SUBMISSION_KEY': 'fixture-flow-token-1'}
            self.assertEqual(self.call('jobs', **lookup)[1]['submitted_job'], job['job_id'])
            self.assertIsNone(self.call('jobs', HTTP_X_SUBMISSION_KEY='never-submitted-token')[1]['submitted_job'])
            self.assertEqual(self.call('jobs', HTTP_COOKIE='', **lookup)[0], 403)
            self.assertEqual(self.call('jobs', HTTP_X_SUBMISSION_KEY='short')[0], 400)
            parquet = Path(result['result']['location'])
            self.assertEqual(pq.read_table(parquet).num_rows, result['result']['row_count'])
            self.assertTrue(parquet.is_relative_to(self.root))
            self.assertGreater(result['result']['row_count'], 0)
            self.assertEqual(self.call('jobs/' + job['job_id'], HTTP_COOKIE='')[0], 403)
            parquet.write_bytes(b'corrupt')
            self.assertEqual(self.call('jobs/' + job['job_id'])[0], 409)


if __name__ == '__main__':
    unittest.main()
