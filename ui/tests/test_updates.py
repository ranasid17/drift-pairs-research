"""P2 integration checks with synthetic provider responses only."""
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from drift_data.provider.auth import Credential
from jobs_demo import REQUEST, FAST, CREDENTIAL
from test_jobs import BlockingAdapter
from ui.connection import FixtureAdapter, plan_download, InputError
from ui.jobs import JobWorker, JobError
from ui import library
from ui.download_store import read_download


class RevisedPrices(FixtureAdapter):
    revised = False
    omit = 0

    def send(self, url, headers, **options):
        response = super().send(url, headers, **options)
        if self.revised and '/aggs/' in url:
            data = json.loads(response.body)
            data['results'] = data['results'][self.omit:]
            for row in data['results']:
                for field in 'ohlc':
                    row[field] /= 2
            return replace(response, body=json.dumps(data).encode())
        return response


class Updates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = Credential('demo-connect')
        self.data = dict(ticker='AAPL', start='2025-01-02', end='2025-01-06')

    def worker(self, adapter):
        worker = JobWorker(self.root, adapter=adapter, policy=FAST, share_dispatch=False)
        self.addCleanup(worker.close)
        return worker

    def finish(self, worker, request, token):
        job = worker.submit(request, token, self.key)
        worker.thread.join(10)
        self.assertFalse(worker.thread.is_alive())
        return worker.status(job)

    def test_queue(self):
        for value in ('AAPL,,XOM', 'AAPL,../BAD', ','.join(map(str, range(21)))):
            with self.assertRaises(InputError):
                plan_download(self.root, dict(self.data, ticker=value))
        batch, _ = plan_download(self.root, dict(self.data, ticker='aapl, XXX, AAPL, NVDA'))
        worker = self.worker(FixtureAdapter())
        token = 'multiple-tickers-001'
        status = self.finish(worker, batch, token)
        items = status['batch']
        self.assertEqual([r['state'] for r in items], ['completed', 'failed', 'completed'])
        self.assertEqual(items[1]['error'], 'ticker_not_found')
        self.assertEqual(worker.submit(batch, token, self.key), status['job_id'])
        with self.assertRaisesRegex(JobError, 'IDEMPOTENCY_CONFLICT'):
            worker.submit(batch[::-1], token, self.key)
        self.assertEqual(len(library.catalog(self.root)['items']), 2)

    def test_cancel_queue(self):
        adapter = BlockingAdapter()
        worker = self.worker(adapter)
        job = worker.submit((REQUEST, replace(REQUEST, ticker='NVDA')), 'cancel-this-queue', CREDENTIAL)
        try:
            self.assertTrue(adapter.entered.wait(5))
            worker.cancel(job)
        finally:
            adapter.released.set()
        worker.thread.join(10)
        self.assertEqual([r['state'] for r in worker.status(job)['batch']], ['cancelled'] * 2)

    def test_reopen_queue(self):
        worker = self.worker(FixtureAdapter())
        # Simulate loss of the process after SQLite commit and before dispatch.
        worker._start = lambda *args: None
        job = worker.submit((REQUEST, replace(REQUEST, ticker='NVDA')), 'resume-this-queue', self.key)
        worker.close()
        worker = self.worker(FixtureAdapter())
        self.assertEqual([r['job_id'] for r in worker.pending()], [job])
        worker.resume(job, self.key)
        worker.thread.join(10)
        self.assertEqual([r['state'] for r in worker.status(job)['batch']], ['completed'] * 2)

    def test_incomplete_or_empty_refresh_preserves_original(self):
        adapter = RevisedPrices()
        worker = self.worker(adapter)
        parent = self.finish(worker, replace(REQUEST, adjusted=True), 'previous-prices-001')['dataset_id']
        adapter.revised = True
        request = replace(REQUEST, end=date(2025, 1, 8), adjusted=True, parent_id=parent)
        for omit, error in [(1, 'incomplete_refresh'), (99, 'no_new_bars')]:
            adapter.omit = omit
            result = self.finish(worker, request, f'refresh-prices-{omit}')
            self.assertEqual(result['error'], error)
            self.assertEqual([r['id'] for r in library.catalog(self.root)['items']], [parent])

    def test_updates_preserve_original_and_reprice_on_split(self):
        adapter = RevisedPrices()
        worker = self.worker(adapter)
        for adjusted in (False, True):
            original = self.finish(worker, replace(REQUEST, adjusted=adjusted), f'original-dataset-{adjusted}')
            parent = original['dataset_id']
            data = dict(self.data, adjusted=adjusted, parent_id=parent)
            later = dict(data, end='2025-01-08')
            for bad in (data, dict(later, ticker='NVDA'), dict(later, adjusted=not adjusted)):
                with self.assertRaises(InputError):
                    plan_download(self.root, bad)
            plan, _ = plan_download(self.root, dict(data, end='2025-01-08'))
            self.assertEqual(plan[0].start, date(2025, 1, 2 if adjusted else 7))
            adapter.revised = adjusted
            result = self.finish(worker, plan[0], f'updated-dataset-{adjusted}')
            self.assertEqual(result['state'], 'completed', result)
            child = result['dataset_id']
            self.assertEqual(read_download(self.root, child)['parent_id'], parent)
            previous = library.bars(self.root, parent)['items']
            updated = library.bars(self.root, child)['items']
            self.assertEqual(len(updated), len(previous) + 2)
            self.assertEqual(float(previous[0]['open']), 100)
            self.assertEqual(float(updated[0]['open']), 50 if adjusted else 100)
            self.assertEqual(len(set(row['session_date'] for row in updated)), len(updated))
