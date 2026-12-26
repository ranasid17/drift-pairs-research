"""State, crash recovery, and service boundary checks for U06."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import fcntl
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from drift_data.provider.dispatch import read_dispatch
from drift_data.storage.store import Store
from jobs_demo import (CANARY, CREDENTIAL, FAST, NEXT, REQUEST, bars, crash,
                       fixture_worker, wait_for)
from test_provider_adapter import FakeAdapter, aggregates, reference, response
from ui.app import Application
from ui.download_store import publish_download, read_download
from ui.jobs import ACTIVE, TRANSITIONS, JobError, _sealed, _unseal


class BlockingAdapter(FakeAdapter):
    def __init__(self):
        super().__init__([reference(), bars(2, next_url=NEXT)])
        self.entered = threading.Event()
        self.released = threading.Event()

    def send(self, url, headers, **options):
        if '/aggs/' in url:
            self.entered.set()
            if not self.released.wait(5):
                raise AssertionError('fixture did not release')
        return super().send(url, headers, **options)


class JobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def worker(self, adapter, **options):
        worker = fixture_worker(self.root, adapter, **options)
        self.addCleanup(worker.close)
        return worker

    def test_every_transition_and_terminal_immutability(self):
        worker = self.worker(FakeAdapter([]))
        for start in TRANSITIONS:
            for target in TRANSITIONS:
                with self.subTest(start=start, target=target), worker._db() as db, db:
                    db.execute('DELETE FROM jobs')
                    db.execute('INSERT INTO jobs(id,token_hash,descriptor,state) VALUES (?,?,?,?)',
                               ('fixture', 'fixture', b'', start))
                    if target in TRANSITIONS[start]:
                        worker._transition(db, 'fixture', target)
                        self.assertEqual(worker._row(db, 'fixture')['state'], target)
                    else:
                        with self.assertRaisesRegex(JobError, 'INVALID_JOB_STATE'):
                            worker._transition(db, 'fixture', target)
        self.assertEqual(set(ACTIVE), {'queued', 'running', 'waiting_for_rate_limit', 'cancel_requested'})

    def test_duplicate_concurrent_busy_and_cancel_during_acquisition(self):
        adapter = BlockingAdapter()
        worker = self.worker(adapter)
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                ids = list(pool.map(lambda _: worker.submit(REQUEST, 'shared-submit-key', CREDENTIAL), range(8)))
            self.assertEqual(len(set(ids)), 1)
            self.assertTrue(adapter.entered.wait(5))
            with self.assertRaisesRegex(JobError, 'JOB_BUSY'):
                self.worker(FakeAdapter([]))
            with self.assertRaisesRegex(JobError, 'IDEMPOTENCY_CONFLICT'):
                worker.submit(replace(REQUEST, ticker='XOM'), 'shared-submit-key', CREDENTIAL)
            with self.assertRaisesRegex(JobError, 'JOB_BUSY'):
                worker.submit(REQUEST, 'different-submit-key', CREDENTIAL)
            worker.cancel(ids[0])
            worker.cancel(ids[0])
            self.assertEqual(worker.status(ids[0])['state'], 'cancel_requested')
        finally:
            adapter.released.set()
        status = wait_for(worker, ids[0], {'cancelled'})
        self.assertEqual(status['completed_pages'], 1)
        self.assertIsNone(status['dataset_id'])
        self.assertFalse((self.root / 'downloads/v1/catalog.sqlite3').exists())

    def test_shutdown_preserves_interrupted_job_until_service_releases_lock(self):
        adapter = BlockingAdapter()
        worker = self.worker(adapter)
        try:
            job = worker.submit(REQUEST, 'fixture-exit-test', CREDENTIAL)
            self.assertTrue(adapter.entered.wait(5))
            worker.request_stop()
        finally:
            adapter.released.set()
        wait_for(worker, job, {'interrupted'})
        with self.assertRaisesRegex(JobError, 'JOB_BUSY'):
            self.worker(FakeAdapter([]))
        worker.close()
        reopened = self.worker(FakeAdapter([]))
        self.assertEqual(reopened.status(job)['state'], 'interrupted')

    def test_retry_wait_cancel_and_retry_exhaustion(self):
        rate = response(status=429, headers={'Retry-After': '20'})
        adapter = FakeAdapter([reference(), rate, rate, rate])
        worker = self.worker(adapter, deadline_seconds=40)
        job = worker.submit(REQUEST, 'fixture-rate-limit', CREDENTIAL)
        self.assertGreaterEqual(wait_for(worker, job, {'waiting_for_rate_limit'}, retry=True)['retry_after_seconds'], 19)
        self.assertEqual(len(adapter.urls), 2)
        worker.cancel_active()
        wait_for(worker, job, {'cancelled'})
        worker.close()
        worker = self.worker(FakeAdapter([reference(), response(status=429, headers={'Retry-After': '0'})]),
                             policy=replace(FAST, max_attempts=1))
        job = worker.submit(REQUEST, 'fixture-retry-exhausted', CREDENTIAL)
        self.assertEqual(wait_for(worker, job, {'failed'})['error'], 'retry_exhausted')

    def test_deadline_and_dispatch_budget(self):
        cases = [
            ('deadline_exceeded', {'deadline_seconds': 3},
             [reference(), response(status=429, headers={'Retry-After': '100'})]),
            ('attempt_budget_exhausted', {'max_attempts': 1}, [reference()]),
        ]
        for index, (error, limits, events) in enumerate(cases):
            with self.subTest(error=error), fixture_worker(self.root, FakeAdapter(events), **limits) as worker:
                job = worker.submit(REQUEST, f'fixture-budget-{index}', CREDENTIAL)
                self.assertEqual(wait_for(worker, job, {'failed'})['error'], error)

    def test_shared_foundation_lock_and_reservations(self):
        adapter = FakeAdapter([reference(), aggregates(results=[])])
        with patch('ui.jobs.remaining_wait', return_value=0) as delay:
            worker = self.worker(adapter, share_dispatch=True)
            job = worker.submit(REQUEST, 'fixture-shared-dispatch', CREDENTIAL)
            self.assertEqual(wait_for(worker, job, {'completed'})['requests_reserved'], 2)
            self.assertEqual(delay.call_count, 2)
            self.assertIsNotNone(delay.call_args.args[0])
            self.assertIsNotNone(read_dispatch(self.root))
            worker.close()
        store = Store(self.root, lock_timeout=.05)
        with store._lock('doctor', 'invocation'):
            worker = self.worker(FakeAdapter([]), share_dispatch=True)
            with patch('ui.jobs.Store', return_value=store):
                job = worker.submit(REQUEST, 'fixture-legacy-lock', CREDENTIAL)
                self.assertEqual(wait_for(worker, job, {'failed'})['requests_reserved'], 0)

    def test_empty_and_repeat_preserve_prior_artifact(self):
        events = [reference(), bars(2), reference(), aggregates(results=[])]
        worker = self.worker(FakeAdapter(events))
        first = wait_for(worker, worker.submit(REQUEST, 'fixture-nonempty-token', CREDENTIAL), {'completed'})
        second = wait_for(worker, worker.submit(REQUEST, 'fixture-empty-token', CREDENTIAL), {'completed'})
        self.assertEqual(first['coverage']['outcome'], 'partial')
        self.assertEqual(second['coverage']['outcome'], 'empty')
        self.assertEqual(read_download(self.root, first['dataset_id'])['row_count'], 1)
        self.assertEqual(read_download(self.root, second['dataset_id'])['row_count'], 0)

    def test_process_exit_restart_resume_and_canary(self):
        self.assertEqual(crash(self.root), 23)
        adapter = FakeAdapter([bars(6)])
        worker = self.worker(adapter)
        job = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        self.assertEqual(worker.status(job)['state'], 'interrupted')
        self.assertEqual(worker.status(job)['completed_pages'], 1)
        self.assertEqual(worker.pending(), [{
            'job_id': job, 'state': 'interrupted', 'completed_pages': 1, 'observed_rows': 1,
            'publishing': False, 'request': {'ticker': 'AAPL', 'start': '2025-01-02',
                                              'end': '2025-01-06', 'adjusted': False}
        }])
        self.assertEqual(adapter.urls, [])
        with self.assertRaisesRegex(JobError, 'CREDENTIAL_REQUIRED'):
            worker.resume(job, None)
        worker.resume(job, type(CREDENTIAL)('fresh-fixture-credential'))
        complete = wait_for(worker, job, {'completed'})
        self.assertEqual(len(adapter.urls), 1)
        self.assertIn('cursor=two', adapter.urls[0])
        self.assertEqual(complete['requests_reserved'], 4)
        self.assertEqual(complete['coverage']['missing_sessions'], ['2025-01-03'])
        for path in self.root.rglob('*'):
            if path.is_file():
                self.assertNotIn(CANARY.encode(), path.read_bytes(), str(path))
        self.assertNotIn(CANARY, json.dumps(complete))

    def test_checkpoint_corrupt_missing_and_incompatible(self):
        self.assertEqual(crash(self.root), 23)
        worker = self.worker(FakeAdapter([]))
        job = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        with worker._db() as db, db:
            item = db.execute('SELECT checkpoint FROM pages WHERE job=?', (job,)).fetchone()['checkpoint']
            original = worker._row(db, job)['descriptor']
            db.execute('UPDATE pages SET checkpoint=? WHERE job=?', (b'{}', job))
        with self.assertRaisesRegex(JobError, 'CHECKPOINT_INVALID'):
            worker.resume(job, CREDENTIAL)
        with worker._db() as db, db:
            db.execute('DELETE FROM pages WHERE job=?', (job,))
        with self.assertRaisesRegex(JobError, 'CHECKPOINT_INVALID'):
            worker.resume(job, CREDENTIAL)
        with worker._db() as db, db:
            db.execute('INSERT INTO pages VALUES (?,?,?)', (job, 1, item))
            incompatible = _sealed(dict(_unseal(original), version=999))
            db.execute('UPDATE jobs SET descriptor=? WHERE id=?', (incompatible, job))
        self.assertIsNone(worker.pending()[0]['request'])
        with self.assertRaisesRegex(JobError, 'CHECKPOINT_INVALID'):
            worker.resume(job, CREDENTIAL)
        self.assertEqual(worker.adapter.urls, [])

    def test_catalog_failure_never_completes(self):
        def fail_catalog(root, result):
            connect = sqlite3.connect

            def fail_on_catalog(path, *args, **kwargs):
                if str(path).endswith('catalog.sqlite3'):
                    raise OSError(CANARY)
                return connect(path, *args, **kwargs)

            with patch('ui.download_store.sqlite3.connect', side_effect=fail_on_catalog):
                return publish_download(root, result)

        worker = self.worker(FakeAdapter([reference(), bars(2)]), publisher=fail_catalog)
        job = worker.submit(REQUEST, 'fixture-catalog-failure', CREDENTIAL)
        failed = wait_for(worker, job, {'failed'})
        self.assertIsNone(failed['dataset_id'])
        self.assertNotIn(CANARY, str(failed))
        self.assertFalse((self.root / 'downloads/v1/catalog.sqlite3').exists())

    def test_busy_u05_writer_has_a_finite_lock_timeout(self):
        base = self.root / 'downloads/v1'
        with fixture_worker(self.root, FakeAdapter([reference(), bars(2)])) as worker:
            with (base / 'writer.lock').open('a+b') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                with patch('ui.jobs.publish_download', side_effect=lambda root, result, **_:
                           publish_download(root, result, lock_timeout=.05)):
                    job = worker.submit(REQUEST, 'fixture-writer-timeout', CREDENTIAL)
                    self.assertEqual(wait_for(worker, job, {'failed'})['error'], 'publication_failed')
        self.assertFalse((base / 'catalog.sqlite3').exists())

    def test_catalog_commit_before_process_exit_is_recovered_without_network(self):
        self.assertEqual(crash(self.root, after_catalog=True), 24)
        with sqlite3.connect(self.root / 'downloads/v1/catalog.sqlite3') as db:
            before = db.execute('SELECT id FROM datasets').fetchall()
        self.assertEqual(len(before), 1)
        worker = self.worker(FakeAdapter([]))
        job = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        self.assertEqual(worker.status(job)['state'], 'interrupted')
        worker.resume(job, CREDENTIAL)
        complete = wait_for(worker, job, {'completed'})
        self.assertEqual(complete['dataset_id'], before[0][0])
        self.assertEqual(worker.adapter.urls, [])
        with sqlite3.connect(self.root / 'downloads/v1/catalog.sqlite3') as db:
            self.assertEqual(db.execute('SELECT id FROM datasets').fetchall(), before)

    def test_protected_api_reloads_and_disconnect(self):
        adapter = BlockingAdapter()
        worker = self.worker(adapter)
        authority = '127.0.0.1:8765'
        app = Application(self.root, 8765, jobs=worker,
                          job_session=lambda sid, preview: (REQUEST, CREDENTIAL))

        def call(path, *, method='GET', cookie='', csrf='', data=None):
            body = json.dumps(data).encode() if data is not None else b''
            env = {'PATH_INFO': '/api/v1' + path, 'REQUEST_METHOD': method, 'HTTP_HOST': authority,
                   'HTTP_ORIGIN': 'http://' + authority, 'HTTP_COOKIE': cookie, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(body)), 'wsgi.input': BytesIO(body)}
            result = []
            payload = json.loads(b''.join(app(env, lambda status, headers: result.extend([status, dict(headers)]))))
            return result[0], result[1], payload

        try:
            _, headers, bootstrap = call('/session/bootstrap')
            cookie = headers['Set-Cookie'].split(';')[0]
            csrf = bootstrap['csrf_token']
            data = {'preview_id': 'fixture-preview', 'idempotency_key': 'fixture-submit-token'}
            self.assertEqual(call('/jobs', method='POST', cookie=cookie, data=data)[0], '403 Forbidden')
            status, _, payload = call('/jobs', method='POST', cookie=cookie, csrf=csrf, data=data)
            self.assertEqual(status, '202 Accepted')
            job = payload['job_id']
            self.assertTrue(adapter.entered.wait(5))
            call('/session/bootstrap', cookie=cookie)
            self.assertEqual(call('/jobs')[0], '403 Forbidden')
            self.assertEqual(call('/jobs', cookie=cookie)[2]['items'][0]['job_id'], job)
            self.assertEqual(call('/jobs/' + job)[0], '403 Forbidden')
            self.assertEqual(call('/jobs/' + job, cookie=cookie)[2]['state'], 'running')
            call('/session/disconnect', method='POST', cookie=cookie, csrf=csrf)
            self.assertEqual(worker.status(job)['state'], 'cancel_requested')
        finally:
            adapter.released.set()
        wait_for(worker, job, {'cancelled'})

    def test_orderly_shutdown_interrupts_acquisition(self):
        adapter = BlockingAdapter()
        worker = self.worker(adapter)
        job = worker.submit(REQUEST, 'fixture-shutdown-key', CREDENTIAL)
        try:
            self.assertTrue(adapter.entered.wait(5))
            with ThreadPoolExecutor(max_workers=1) as pool:
                closed = pool.submit(worker.close)
                try:
                    self.assertTrue(worker.stop.wait(5))
                finally:
                    adapter.released.set()
                closed.result(timeout=5)
        finally:
            adapter.released.set()
        self.assertEqual(worker.status(job)['state'], 'interrupted')
        self.assertIsNone(worker.status(job)['dataset_id'])
