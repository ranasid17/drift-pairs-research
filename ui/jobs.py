"""Durable execution of one local daily download at a time."""
from contextlib import closing, nullcontext
from dataclasses import asdict
from datetime import date, datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid

from drift_data.provider.aggregate_contract import DAILY_CONTRACT
from drift_data.provider.auth import Credential
from drift_data.provider.dispatch import read_dispatch, record_dispatch, remaining_wait
from drift_data.provider.doctor import atomic
from drift_data.provider.errors import FailureCode, ProviderError
from drift_data.provider.http import HTTPSAdapter
from drift_data.provider.transport import Page, Policy
from drift_data.storage.store import Store, canonical, digest

from .download_store import DownloadError, IncompleteRefresh, NoNewBars, _private_dir, publish_download
from .provider_adapter import AdapterError, DailyProvider, DailyRequest, Instrument

ACTIVE = ('queued', 'running', 'waiting_for_rate_limit', 'cancel_requested')
TRANSITIONS = {
    'queued': {'running', 'cancel_requested', 'interrupted', 'failed'},
    'running': {'waiting_for_rate_limit', 'cancel_requested', 'completed', 'interrupted', 'failed'},
    'waiting_for_rate_limit': {'running', 'cancel_requested', 'interrupted', 'failed'},
    'cancel_requested': {'cancelled', 'interrupted'},
    'interrupted': {'queued'},
    'cancelled': set(),
    'failed': set(),
    'completed': set(),
}
CHECKPOINT_VERSION = 1


class JobError(ValueError):
    """A public, fixed job error code."""


class _Stopped(Exception):
    pass


def _key(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', value):
        raise JobError('INVALID_JOB_KEY')
    return value


def _credential(value):
    if not isinstance(value, Credential):
        raise JobError('CREDENTIAL_REQUIRED')


def _sealed(payload):
    body = canonical(payload)
    return canonical({'payload': payload, 'sha256': digest(body)})


def _unseal(body):
    value = json.loads(body)
    payload = value['payload']
    if value['sha256'] != digest(canonical(payload)):
        raise ValueError('checkpoint checksum')
    return payload


class JobWorker:
    """Own a workspace until close. Credentials are passed only to its thread."""

    def __init__(self, workspace, *, adapter=None, policy=None, max_attempts=80,
                 deadline_seconds=300, publisher=None, share_dispatch=True):
        if type(max_attempts) is not int or not 1 <= max_attempts <= 5000:
            raise ValueError('Invalid request budget.')
        if (type(deadline_seconds) not in (int, float) or not math.isfinite(deadline_seconds)
                or not 0 < deadline_seconds <= 1200):
            raise ValueError('Invalid job deadline.')
        if adapter is None and not share_dispatch:
            raise ValueError('Live dispatch requires the shared ledger.')
        self.root = Path(workspace).resolve(strict=True)
        downloads = _private_dir(self.root, 'downloads')
        base = _private_dir(_private_dir(downloads, 'v1'), 'jobs')
        self.database = base / 'jobs.sqlite3'
        self.adapter = adapter if adapter is not None else HTTPSAdapter()
        self.policy = policy or Policy(allowed_hosts=('api.massive.com',))
        self.max_attempts = max_attempts
        self.deadline_seconds = deadline_seconds
        self.publisher = publisher
        self.share_dispatch = share_dispatch
        self.condition = threading.Condition()
        self.stop = threading.Event()
        self.thread = None
        self.closing = False
        self.owner = os.open(base / 'worker.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.owner)
            raise JobError('JOB_BUSY') from None
        try:
            if self.database.is_symlink():
                raise JobError('INVALID_JOB_STORE')
            with self._db() as db, db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS jobs (
                        id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
                        descriptor BLOB NOT NULL, state TEXT NOT NULL,
                        instrument BLOB, attempts INTEGER NOT NULL DEFAULT 0,
                        pages INTEGER NOT NULL DEFAULT 0, rows INTEGER NOT NULL DEFAULT 0,
                        retry_until REAL, publishing INTEGER NOT NULL DEFAULT 0,
                        error TEXT, dataset TEXT, coverage TEXT
                    );
                    CREATE TABLE IF NOT EXISTS batches (
                        job TEXT PRIMARY KEY REFERENCES jobs(id), first_job TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS batch_group ON batches(first_job);
                    CREATE TABLE IF NOT EXISTS pages (
                        job TEXT NOT NULL REFERENCES jobs(id), idx INTEGER NOT NULL,
                        checkpoint BLOB NOT NULL, PRIMARY KEY(job, idx)
                    );
                """)
                for row in db.execute("SELECT id,state FROM jobs WHERE state IN (?,?,?,?)", ACTIVE):
                    self._transition(db, row['id'], 'interrupted')
        except BaseException:
            os.close(self.owner)
            raise

    def _db(self):
        db = sqlite3.connect(self.database, timeout=5)
        db.row_factory = sqlite3.Row
        return closing(db)

    def _row(self, db, job_id):
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        if row is None:
            raise JobError('JOB_NOT_FOUND')
        return row

    def _transition(self, db, job_id, state, *, retry_until=None, error=None):
        current = self._row(db, job_id)['state']
        if state not in TRANSITIONS[current]:
            raise JobError('INVALID_JOB_STATE')
        db.execute('UPDATE jobs SET state=?, retry_until=?, error=? WHERE id=?',
                   (state, retry_until, error, job_id))

    def _ensure_available(self, db):
        if self.closing:
            raise JobError('WORKER_CLOSED')
        if db.execute('SELECT 1 FROM jobs WHERE state IN (?,?,?,?)', ACTIVE).fetchone():
            raise JobError('JOB_BUSY')

    @staticmethod
    def _request_descriptor(request):
        return {**({'parent_id': request.parent_id} if request.parent_id else {}),
                'version': CHECKPOINT_VERSION, 'contract': DAILY_CONTRACT, 'adjusted': request.adjusted,
                'provider': 'massive', 'frequency': 'day', 'ticker': request.ticker,
                'start': request.start.isoformat(), 'end': request.end.isoformat()}

    def submit(self, request, token, credential):
        requests = request if isinstance(request, tuple) else (request,)
        if not 1 <= len(requests) <= 20 or not all(isinstance(r, DailyRequest) for r in requests):
            raise JobError('INVALID_REQUEST')
        token_hash = digest(_key(token).encode())
        descriptors = [_sealed(self._request_descriptor(r)) for r in requests]
        with self.condition, self._db() as db:
            if self.closing:
                raise JobError('WORKER_CLOSED')
            prior = db.execute('SELECT id,descriptor FROM jobs WHERE token_hash=?', (token_hash,)).fetchone()
            if prior:
                members = self._members(db, prior['id']) or [prior]
                if [row['descriptor'] for row in members] != descriptors:
                    raise JobError('IDEMPOTENCY_CONFLICT')
                return prior['id']
            _credential(credential)
            self._ensure_available(db)
            first = uuid.uuid4().hex
            with db:
                for i, descriptor in enumerate(descriptors):
                    job_id = uuid.uuid4().hex if i else first
                    key = digest(f'{first}:{i}'.encode()) if i else token_hash
                    db.execute('INSERT INTO jobs (id,token_hash,descriptor,state) VALUES (?,?,?,?)',
                               (job_id, key, descriptor, 'queued'))
                    if len(requests) > 1:
                        db.execute('INSERT INTO batches VALUES (?,?)', (job_id, first))
            self._start(first, credential, requests[0], None, ())
            return first

    @staticmethod
    def _members(db, job_id):
        return db.execute('''SELECT jobs.* FROM jobs JOIN batches ON jobs.id=batches.job
                             WHERE first_job=(SELECT first_job FROM batches WHERE job=?)
                             ORDER BY jobs.rowid''', (job_id,)).fetchall()

    def _frozen_request(self, row):
        try:
            descriptor = _unseal(row['descriptor'])
            request = DailyRequest(descriptor['ticker'], date.fromisoformat(descriptor['start']),
                                   date.fromisoformat(descriptor['end']), descriptor['adjusted'], descriptor.get('parent_id'))
            if descriptor != self._request_descriptor(request):
                raise ValueError('checkpoint version')
            return request
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
            raise JobError('CHECKPOINT_INVALID') from None

    def _checkpoint(self, db, row):
        job_id = row['id']
        request = self._frozen_request(row)
        try:
            binding = [job_id, digest(row['descriptor'])]
            instrument = None
            if row['instrument'] is not None:
                saved = _unseal(row['instrument'])
                if saved['binding'] != binding:
                    raise ValueError('checkpoint instrument binding')
                instrument = Instrument(**saved['instrument'])
                if instrument.ticker != request.ticker:
                    raise ValueError('checkpoint instrument')
            pages = []
            for record in db.execute('SELECT idx,checkpoint FROM pages WHERE job=? ORDER BY idx', (job_id,)):
                saved = _unseal(record['checkpoint'])
                if saved['binding'] != binding:
                    raise ValueError('checkpoint page binding')
                fields = saved['page']
                fields['sanitized_body'] = fields['sanitized_body'].encode()
                fields['parameters'] = tuple(map(tuple, fields['parameters']))
                page = Page(**fields)
                if (record['idx'] != page.page_index or page.page_index != len(pages) + 1
                        or digest(page.sanitized_body) != page.storage_hash
                        or (pages and pages[-1].next_page_fingerprint != page.request_fingerprint)):
                    raise ValueError('checkpoint page chain')
                pages.append(page)
            if (len(pages) != row['pages'] or sum(p.row_count for p in pages) != row['rows']
                    or (pages and instrument is None)):
                raise ValueError('checkpoint progress')
            return request, instrument, tuple(pages)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
            raise JobError('CHECKPOINT_INVALID') from None

    def resume(self, job_id, credential):
        _credential(credential)
        with self.condition, self._db() as db:
            row = self._row(db, job_id)
            if row['state'] != 'interrupted':
                raise JobError('INVALID_JOB_STATE')
            self._ensure_available(db)
            remaining = [r for r in self._members(db, job_id) if r['state'] == 'interrupted'] or [row]
            job_id = remaining[0]['id']
            request, instrument, pages = self._checkpoint(db, remaining[0])
            with db:
                for member in remaining:
                    self._transition(db, member['id'], 'queued')
            self._start(job_id, credential, request, instrument, pages)
        return job_id

    def _start(self, job_id, credential, request, instrument, pages):
        self.stop.clear()
        self.thread = threading.Thread(target=self._drain, args=(job_id, credential, request, instrument, pages))
        try:
            self.thread.start()
        except RuntimeError:
            with self._db() as db, db:
                for member in self._members(db, job_id) or [self._row(db, job_id)]:
                    if member['state'] == 'queued':
                        self._transition(db, member['id'], 'interrupted')
            self.thread = None
            raise JobError('WORKER_UNAVAILABLE') from None

    def _drain(self, job_id, credential, request, instrument, pages):
        while True:
            self._run(job_id, credential, request, instrument, pages)
            with self.condition, self._db() as db, db:
                pending = [r for r in self._members(db, job_id) if r['state'] == 'queued']
                for row in pending:
                    if self.closing:
                        self._transition(db, row['id'], 'interrupted')
                        continue
                    try:
                        request, instrument, pages = self._checkpoint(db, row)
                    except JobError:
                        self._transition(db, row['id'], 'failed', error='checkpoint_invalid')
                        continue
                    job_id = row['id']
                    break
                else:
                    return

    def submitted_job(self, token):
        """Resolve a lost submission response even after the worker finishes."""
        token_hash = digest(_key(token).encode())
        with self._db() as db:
            row = db.execute('SELECT id FROM jobs WHERE token_hash=?', (token_hash,)).fetchone()
            return row['id'] if row else None

    def pending(self):
        # Discovery reads only request metadata. Verify pages under the worker lock on resume.
        with self._db() as db:
            rows = db.execute("SELECT * FROM jobs WHERE state IN (?,?,?,?,?) ORDER BY rowid DESC",
                              (*ACTIVE, 'interrupted'))
            items = []
            seen = set()
            for row in rows:
                members = self._members(db, row['id'])
                if members:
                    first = members[0]['id']
                    if first in seen:
                        continue
                    seen.add(first)
                    row = next(r for r in members if r['state'] in (*ACTIVE, 'interrupted'))
                summary = self._summary(row)
                if members:
                    summary['remaining'] = [self._summary(r)['request'] for r in members
                                            if r['state'] in (*ACTIVE, 'interrupted')]
                items.append(summary)
            return items

    def _summary(self, row):
        try:
            request = self._frozen_request(row)
            details = {'ticker': request.ticker, 'start': request.start.isoformat(),
                       'end': request.end.isoformat(), 'adjusted': request.adjusted}
        except JobError:
            details = None
        return {'job_id': row['id'], 'state': row['state'], 'completed_pages': row['pages'],
                'observed_rows': row['rows'], 'request': details, 'publishing': bool(row['publishing'])}

    def status(self, job_id):
        with self._db() as db:
            row = self._row(db, job_id)
            members = self._members(db, job_id)
            batch = [{**self._summary(r), 'dataset_id': r['dataset'], 'error': r['error'],
                      'retry_after_seconds': math.ceil(max(0, (r['retry_until'] or 0) - time.time()))}
                     for r in members]
            return {**({'batch': batch} if batch else {}), **self._summary(row), 'requests_reserved': row['attempts'],
                    'retry_after_seconds': (None if row['retry_until'] is None else
                                            math.ceil(max(0, row['retry_until'] - time.time()))),
                    'error': row['error'], 'dataset_id': row['dataset'],
                    'coverage': json.loads(row['coverage']) if row['coverage'] else None}

    def _cancel(self, db, job_id):
        members = self._members(db, job_id) or [self._row(db, job_id)]
        active = [r for r in members if r['state'] in ACTIVE and not r['publishing']]
        if not active:
            raise JobError('INVALID_JOB_STATE')
        for row in active:
            if row['state'] != 'cancel_requested':
                self._transition(db, row['id'], 'cancel_requested')
            if row['state'] == 'queued' and len(members) > 1:
                self._transition(db, row['id'], 'cancelled')
        self.stop.set()

    def cancel(self, job_id):
        with self.condition, self._db() as db, db:
            self._cancel(db, job_id)

    def cancel_active(self):
        with self.condition, self._db() as db, db:
            row = db.execute('SELECT id FROM jobs WHERE state IN (?,?,?,?) AND publishing=0', ACTIVE).fetchone()
            if row:
                self._cancel(db, row['id'])
            return bool(row)

    def request_stop(self):
        """Interrupt work but retain ownership until HTTP requests drain."""
        with self.condition:
            self.closing = True
            self.stop.set()

    def close(self):
        self.request_stop()
        if self.thread is not None:
            self.thread.join()
        with self.condition:
            if self.owner is not None:
                os.close(self.owner)
                self.owner = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _boundary(self, deadline):
        if self.stop.is_set():
            raise _Stopped
        if time.monotonic() >= deadline:
            raise ProviderError(FailureCode.DEADLINE)

    def _save(self, job_id, *, instrument=None, page=None):
        with self.condition, self._db() as db, db:
            row = self._row(db, job_id)
            binding = [job_id, digest(row['descriptor'])]
            if instrument is not None:
                body = _sealed({'binding': binding, 'instrument': asdict(instrument)})
                db.execute('UPDATE jobs SET instrument=? WHERE id=?', (body, job_id))
            else:
                fields = asdict(page)
                fields['sanitized_body'] = page.sanitized_body.decode()
                body = _sealed({'binding': binding, 'page': fields})
                db.execute('INSERT INTO pages VALUES (?,?,?)', (job_id, page.page_index, body))
                db.execute('UPDATE jobs SET pages=pages+1,rows=rows+? WHERE id=?', (page.row_count, job_id))

    def _run(self, job_id, credential, request, instrument, pages):
        deadline = time.monotonic() + self.deadline_seconds
        error = None
        try:
            with self.condition, self._db() as db, db:
                self._boundary(deadline)
                self._transition(db, job_id, 'running')
            dispatch = _Dispatch(self, job_id, deadline)
            # The foundation invocation lock is outermost. U05 then takes its
            # own writer lock. No job database transaction spans either lock acquisition.
            invocation = Store(self.root)._lock('doctor', 'invocation') if self.share_dispatch else nullcontext()
            with invocation:
                result = self._acquire(credential, request, instrument, pages, dispatch)
                with self.condition, self._db() as db, db:
                    self._boundary(deadline)
                    db.execute('UPDATE jobs SET publishing=1 WHERE id=?', (job_id,))
                # Once publication starts, cancellation cannot retract a catalog entry.
                if self.publisher is None:
                    dataset, coverage = publish_download(self.root, result, lock_timeout=5)
                else:
                    dataset, coverage = self.publisher(self.root, result)
            with self.condition, self._db() as db, db:
                db.execute('UPDATE jobs SET dataset=?,coverage=? WHERE id=?',
                           (dataset, canonical(coverage), job_id))
                self._transition(db, job_id, 'completed')
            return
        except _Stopped:
            pass
        except (ProviderError, AdapterError) as exc:
            error = str(exc.code)
        except IncompleteRefresh:
            error = 'incomplete_refresh'
        except NoNewBars:
            error = 'no_new_bars'
        except DownloadError:
            error = 'publication_failed'
        except Exception:
            error = 'job_failed'
        finally:
            # Avoid keeping the authorization material alive during terminal bookkeeping.
            del credential
        with self.condition, self._db() as db, db:
            current = self._row(db, job_id)['state']
            if current == 'cancelled':
                return
            state = 'cancelled' if current == 'cancel_requested' else 'interrupted' if self.closing else 'failed'
            self._transition(db, job_id, state, error=error if state == 'failed' else None)

    def _acquire(self, credential, request, instrument, pages, dispatch):
        provider = DailyProvider(credential, online=True, adapter=dispatch,
                                 policy=self.policy, sleep=dispatch.sleep, rate_sleep=dispatch.wait)

        def save_page(page):
            # Provider strings are sanitized upstream. Reject even a numeric
            # lexeme that coincides with the credential before persisting it.
            if credential._value.encode() in page.sanitized_body:
                raise ProviderError(FailureCode.RESPONSE)
            self._save(dispatch.job_id, page=page)

        dispatch.worker._boundary(dispatch.deadline)
        return provider.fetch(request, instrument=instrument, resume_pages=pages,
                              on_instrument=lambda item: self._save(dispatch.job_id, instrument=item),
                              on_page=save_page)


class _Dispatch:
    """Share the legacy rate ledger and reserve each real request before sending."""

    def __init__(self, worker, job_id, deadline):
        self.worker, self.job_id, self.deadline = worker, job_id, deadline

    def _check_wait(self, seconds):
        worker = self.worker
        worker._boundary(self.deadline)
        if seconds >= self.deadline - time.monotonic():
            raise ProviderError(FailureCode.DEADLINE)

    def sleep(self, seconds):
        self._check_wait(seconds)
        self.worker.stop.wait(seconds)
        self.worker._boundary(self.deadline)

    def wait(self, seconds):
        self._check_wait(seconds)
        worker = self.worker
        with worker.condition, worker._db() as db, db:
            worker._boundary(self.deadline)
            worker._transition(db, self.job_id, 'waiting_for_rate_limit', retry_until=time.time() + seconds)
        worker.stop.wait(seconds)
        with worker.condition, worker._db() as db, db:
            worker._boundary(self.deadline)
            worker._transition(db, self.job_id, 'running')

    def send(self, url, headers, **options):
        worker = self.worker
        worker._boundary(self.deadline)
        if worker.share_dispatch:
            delay = remaining_wait(read_dispatch(worker.root))
            if delay:
                self.wait(delay)
        with worker.condition, worker._db() as db, db:
            worker._boundary(self.deadline)
            row = worker._row(db, self.job_id)
            if row['attempts'] >= worker.max_attempts:
                raise ProviderError(FailureCode.BUDGET)
            db.execute('UPDATE jobs SET attempts=attempts+1 WHERE id=?', (self.job_id,))
        if worker.share_dispatch:
            record_dispatch(worker.root, datetime.now(timezone.utc).isoformat(), atomic)
        worker._boundary(self.deadline)
        options['budget'] = min(options['budget'], self.deadline - time.monotonic())
        return worker.adapter.send(url, headers, **options)
