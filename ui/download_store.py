"""Publish complete U04 daily page chains as immutable local downloads."""
from contextlib import closing
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
import uuid

import exchange_calendars
import pyarrow as pa
import pyarrow.parquet as pq

from drift_data.provider.aggregate_contract import daily_label, DAILY_CONTRACT
from drift_data.provider.sanitize import RawNumber, decode
from drift_data.storage.store import canonical, digest, _write, _sync_dir


class DownloadError(ValueError):
    """A download cannot be published or verified."""


class IncompleteRefresh(DownloadError):
    """A refreshed series lost previously observed sessions."""


class NoNewBars(DownloadError):
    """An update returned no bars after the previous requested end."""


class UnpublishedDownload(DownloadError):
    """The dataset is no longer listed in the local catalog."""


SCHEMA = pa.schema([
    pa.field('ticker', pa.string(), nullable=False),
    pa.field('session_date', pa.date32(), nullable=False),
    pa.field('provider_timestamp_ms', pa.int64(), nullable=False),
    *[pa.field(name, pa.decimal128(28, 12), nullable=True)
      for name in ('open', 'high', 'low', 'close', 'volume')],
    pa.field('source_ref', pa.string(), nullable=False),
])


def scheduled_sessions(start, end):
    calendar = exchange_calendars.get_calendar(
        'XNYS', start=(start - timedelta(days=10)).isoformat(),
        end=(end + timedelta(days=10)).isoformat())
    return [stamp.date() for stamp in calendar.sessions_in_range(start.isoformat(), end.isoformat())]


def coverage_runs(start, end, coverage):
    """Group by adjacent scheduled sessions, including across market closures."""
    if not coverage['expected_sessions']:
        return []
    missing = set(coverage['missing_sessions'])
    runs = []
    for session in scheduled_sessions(date.fromisoformat(start), date.fromisoformat(end)):
        day = session.isoformat()
        absent = day in missing
        if not runs or runs[-1]['missing'] != absent:
            runs.append({'start': day, 'end': day, 'count': 0, 'missing': absent})
        runs[-1]['end'] = day
        runs[-1]['count'] += 1
    return runs


def _number(value):
    if not isinstance(value, RawNumber):
        raise DownloadError('Invalid numeric value.')
    try:
        number = Decimal(value)
        with localcontext() as context:
            context.prec = 60
            quantized = number.quantize(Decimal('0.000000000001'))
        if not number.is_finite() or number < 0 or quantized != number or len(quantized.as_tuple().digits) > 28:
            raise ValueError()
        return quantized
    except (ValueError, InvalidOperation):
        raise DownloadError('Numeric value cannot be represented.') from None


def _private_dir(parent, name):
    path = parent / name
    if path.is_symlink():
        raise DownloadError('Invalid storage directory.')
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir() or path.stat().st_mode & 0o077:
        raise DownloadError('Storage directory must be private.')
    return path


def publish_download(root, result, *, lock_timeout=None):
    """Publish a complete chain; the catalog is the final visibility boundary."""
    request, instrument, chain = result.request, result.instrument, result.pages
    if not chain.complete or not chain.pages or instrument.ticker != request.ticker:
        raise DownloadError('An incomplete page chain cannot be published.')
    expected_path = f'/v2/aggs/ticker/{request.ticker}/range/1/day/{request.start}/{request.end}'
    rows = {}
    raw = []
    for index, page in enumerate(chain.pages, 1):
        if (page.page_index != index or page.endpoint_path != expected_path or page.host != 'api.massive.com'
                or page.http_status != 200 or page.response_contract != 'aggregates-v2'
                or digest(page.sanitized_body) != page.storage_hash
                or (index < len(chain.pages) and page.next_page_fingerprint != chain.pages[index].request_fingerprint)
                or (index == len(chain.pages) and page.next_page_fingerprint is not None)):
            raise DownloadError('Page chain integrity failure.')
        payload = decode(page.sanitized_body)
        if not isinstance(payload, dict) or payload.get('ticker') not in (None, request.ticker) or payload.get('adjusted') is not request.adjusted:
            raise DownloadError('Unexpected provider response.')
        page_rows = payload.get('results') or []
        if not isinstance(page_rows, list) or len(page_rows) != page.row_count:
            raise DownloadError('Invalid page row count.')
        raw.append(page.sanitized_body)
        for offset, item in enumerate(page_rows):
            if not isinstance(item, dict) or item.get('ticker', request.ticker) != request.ticker:
                raise DownloadError('Invalid provider row.')
            timestamp = item.get('t')
            if not isinstance(timestamp, RawNumber) or not timestamp.isdigit():
                raise DownloadError('Invalid provider timestamp.')
            try:
                millis = int(timestamp)
                instant = datetime.fromtimestamp(millis // 1000, tz=timezone.utc) + timedelta(milliseconds=millis % 1000)
                session = datetime.fromisoformat(daily_label(instant)).date()
            except (ValueError, OverflowError, OSError, TypeError):
                raise DownloadError('Invalid daily timestamp.') from None
            if not request.start <= session <= request.end:
                raise DownloadError('Bar falls outside the request.')
            values = [_number(item.get(key)) for key in ('o', 'h', 'l', 'c', 'v')]
            opening, high, low, close, volume = values
            if high < max(opening, close, low) or low > min(opening, close, high):
                raise DownloadError('Invalid OHLC values.')
            row = {'ticker': request.ticker, 'session_date': session, 'provider_timestamp_ms': millis,
                   'open': opening, 'high': high, 'low': low, 'close': close, 'volume': volume,
                   'source_ref': f'{page.storage_hash}#/results/{offset}'}
            previous = rows.get(session)
            if previous:
                if any(previous[key] != row[key] for key in ('provider_timestamp_ms', 'open', 'high', 'low', 'close', 'volume')):
                    raise DownloadError('Conflicting duplicate session.')
                continue
            rows[session] = row
    if (sum(page.row_count for page in chain.pages) != chain.row_count
            or chain.empty != (chain.row_count == 0)):
        raise DownloadError('Page chain row count mismatch.')
    parent = None
    if request.parent_id:
        parent = read_download(root, request.parent_id)
        previous_end = date.fromisoformat(parent['end'])
        original_start = date.fromisoformat(parent['start'])
        fetch_start = original_start if request.adjusted else previous_end + timedelta(days=1)
        if (parent['ticker'] != request.ticker or parent['adjusted'] != request.adjusted
                or request.start != fetch_start or parent['daily_contract'] != DAILY_CONTRACT
                or parent['instrument'] != asdict(instrument)):
            raise DownloadError('Incompatible update.')
        if not any(day > previous_end for day in rows):
            raise NoNewBars()
        path = Path(root) / 'downloads/v1/datasets' / request.parent_id / 'bars.parquet'
        for prior in pq.ParquetFile(path).read().to_pylist():
            day = prior['session_date']
            if day > previous_end or prior['ticker'] != request.ticker:
                raise DownloadError('Invalid parent bar.')
            if request.adjusted:
                if day not in rows:
                    raise IncompleteRefresh()
            else:
                rows[day] = prior
        request = replace(request, start=original_start)
    expected = set(scheduled_sessions(request.start, request.end))
    if set(rows) - expected:
        raise DownloadError('Bar falls outside an expected session.')
    ordered = [rows[day] for day in sorted(rows)]
    coverage = {'outcome': 'empty' if not ordered else 'partial' if expected - set(rows) else 'complete',
                'missing_sessions': [day.isoformat() for day in sorted(expected - set(rows))],
                'expected_sessions': len(expected), 'row_count': len(ordered)}
    table = pa.Table.from_pylist(ordered, schema=SCHEMA)
    if request.adjusted:
        table = table.replace_schema_metadata({b'drift.price_basis': b'split-adjusted'})
    sink = pa.BufferOutputStream()
    pq.write_table(table, sink, compression='zstd', version='2.6')
    parquet = sink.getvalue().to_pybytes()
    if pq.read_table(pa.BufferReader(parquet)).to_pylist() != ordered:
        raise DownloadError('Parquet validation failed.')
    descriptor = {'kind': 'vendor_daily_download_v1', 'ticker': request.ticker,
                  'start': request.start.isoformat(), 'end': request.end.isoformat(),
                  'instrument': asdict(instrument), 'daily_contract': DAILY_CONTRACT,
                  'raw_hashes': [digest(value) for value in raw], 'parquet_hash': digest(parquet)}
    if parent:
        descriptor.update(parent_id=request.parent_id, parent_manifest_hash=digest(canonical(parent)),
                          fetch_start=fetch_start.isoformat(),
                          update_mode='full-refresh' if request.adjusted else 'append')
    if request.adjusted:
        descriptor['adjusted'] = True
    identifier = digest(canonical(descriptor))
    coverage_bytes = canonical(coverage)
    manifest = dict(descriptor, dataset_id=identifier, schema_version=1,
                    observed_start=ordered[0]['session_date'].isoformat() if ordered else None,
                    observed_end=ordered[-1]['session_date'].isoformat() if ordered else None,
                    retrieved_at=[page.retrieved_at for page in chain.pages],
                    page_fingerprints=[page.request_fingerprint for page in chain.pages],
                    pagination_complete=True, coverage_hash=digest(coverage_bytes),
                    calendar='XNYS', adjusted=request.adjusted, row_count=len(ordered),
                    duplicate_policy='keep-first-identical-otherwise-reject',
                    coverage_limitations='Missing sessions may have no qualifying trades.',
                    page_metadata=[{'index': page.page_index, 'request_fingerprint': page.request_fingerprint,
                                    'storage_hash': page.storage_hash, 'body_hash': page.body_hash,
                                    'retrieved_at': page.retrieved_at, 'row_count': page.row_count}
                                   for page in chain.pages])
    attempt_page_metadata = manifest['page_metadata']
    root = Path(root).resolve(strict=True)
    base = _private_dir(_private_dir(root, 'downloads'), 'v1')
    datasets = _private_dir(base, 'datasets')
    staging = _private_dir(base, 'staging')
    attempts = _private_dir(base, 'attempts')
    lock_path = base / 'writer.lock'
    if lock_path.is_symlink():
        raise DownloadError('Invalid lock.')
    with lock_path.open('a+b') as lock:
        if lock_timeout is None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        else:
            lock_deadline = time.monotonic() + lock_timeout
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    remaining = lock_deadline - time.monotonic()
                    if remaining <= 0:
                        raise DownloadError('Download writer lock timed out.') from None
                    time.sleep(min(.05, remaining))
        target = datasets / identifier
        stage = Path(tempfile.mkdtemp(prefix='download-', dir=staging))
        try:
            _write(stage / 'bars.parquet', parquet)
            _write(stage / 'coverage.json', coverage_bytes)
            _write(stage / 'manifest.json', canonical(manifest))
            pages_dir = _private_dir(stage, 'pages')
            for index, body in enumerate(raw, 1):
                _write(pages_dir / f'{index:04d}.json', body)
            _sync_dir(pages_dir)
            _sync_dir(stage)
            if target.exists():
                if target.is_symlink():
                    raise DownloadError('Existing artifact conflicts with publication.')
                existing = verify_download(target)
                if any(existing.get(key) != value for key, value in descriptor.items()):
                    raise DownloadError('Existing artifact conflicts with publication.')
                manifest = existing
            else:
                verify_download(stage)
                os.rename(stage, target)
                _sync_dir(datasets)
            attempt_stage = Path(tempfile.mkdtemp(prefix='attempt-', dir=staging))
            try:
                _write(attempt_stage / 'evidence.json', canonical({
                    'dataset_id': identifier, 'pages': attempt_page_metadata,
                    'raw_hashes': manifest['raw_hashes'],
                }))
                for index, body in enumerate(raw, 1):
                    _write(attempt_stage / f'{index:04d}.json', body)
                _sync_dir(attempt_stage)
                os.rename(attempt_stage, attempts / uuid.uuid4().hex)
                _sync_dir(attempts)
            finally:
                if attempt_stage.exists():
                    shutil.rmtree(attempt_stage)
            db_path = base / 'catalog.sqlite3'
            if db_path.is_symlink():
                raise DownloadError('Invalid catalog.')
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute('CREATE TABLE IF NOT EXISTS datasets (id TEXT PRIMARY KEY, manifest_hash TEXT NOT NULL)')
                manifest_hash = digest(canonical(manifest))
                if parent and not db.execute('SELECT 1 FROM datasets WHERE id=? AND manifest_hash=?',
                                             (request.parent_id, descriptor['parent_manifest_hash'])).fetchone():
                    raise DownloadError('Parent unavailable.')
                prior = db.execute('SELECT manifest_hash FROM datasets WHERE id=?', (identifier,)).fetchone()
                if prior and prior[0] != manifest_hash:
                    raise DownloadError('Catalog conflict.')
                db.execute('INSERT OR IGNORE INTO datasets VALUES (?, ?)', (identifier, manifest_hash))
        finally:
            if stage.exists():
                shutil.rmtree(stage)
            fcntl.flock(lock, fcntl.LOCK_UN)
    return identifier, coverage


def verify_download(path):
    """Verify published files before treating an artifact as readable."""
    path = Path(path)
    try:
        if path.is_symlink() or any((path / name).is_symlink() for name in ('manifest.json', 'bars.parquet', 'coverage.json', 'pages')):
            raise DownloadError('Artifact integrity failure.')
        manifest = json.loads((path / 'manifest.json').read_bytes())
        if (_file_digest(path / 'bars.parquet') != manifest['parquet_hash']
                or digest((path / 'coverage.json').read_bytes()) != manifest['coverage_hash']):
            raise DownloadError('Artifact integrity failure.')
        for index, expected in enumerate(manifest['raw_hashes'], 1):
            page = path / 'pages' / f'{index:04d}.json'
            if page.is_symlink() or digest(page.read_bytes()) != expected:
                raise DownloadError('Artifact integrity failure.')
        parquet = pq.ParquetFile(path / 'bars.parquet')
        adjusted = manifest['adjusted']
        expected_metadata = {b'drift.price_basis': b'split-adjusted'} if adjusted else None
        if (type(adjusted) is not bool or parquet.schema_arrow != SCHEMA
                or parquet.schema_arrow.metadata != expected_metadata
                or parquet.metadata.num_rows != manifest['row_count']):
            raise DownloadError('Artifact schema failure.')
        return manifest
    except (OSError, KeyError, ValueError, TypeError, pa.ArrowException):
        raise DownloadError('Artifact verification failed.') from None


def _file_digest(path):
    value = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def read_catalog_manifest(target, identifier, manifest_hash):
    """Read catalog metadata without opening Parquet, coverage or raw pages."""
    path = target / 'manifest.json'
    if target.is_symlink() or path.is_symlink():
        raise DownloadError('Artifact verification failed.')
    try:
        payload = path.read_bytes()
        if digest(payload) == manifest_hash:
            manifest = json.loads(payload)
            if isinstance(manifest, dict) and manifest.get('dataset_id') == identifier:
                return manifest
    except (OSError, ValueError):
        pass
    raise DownloadError('Dataset is unavailable.')


def read_download(root, identifier):
    """Read only cataloged artifacts and verify their manifest and content."""
    if not isinstance(identifier, str) or len(identifier) != 64 or any(c not in '0123456789abcdef' for c in identifier):
        raise DownloadError('Invalid dataset identifier.')
    root = Path(root).resolve(strict=True)
    base = root / 'downloads' / 'v1'
    target = base / 'datasets' / identifier
    if any(path.is_symlink() for path in (root / 'downloads', base, base / 'datasets', target, base / 'catalog.sqlite3')):
        raise DownloadError('Artifact verification failed.')
    try:
        with closing(sqlite3.connect((base / 'catalog.sqlite3').as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute('SELECT manifest_hash FROM datasets WHERE id=?', (identifier,)).fetchone()
        if not row:
            raise UnpublishedDownload('Dataset is unavailable.')
        manifest = read_catalog_manifest(target, identifier, row[0])
        if verify_download(target) != manifest:
            raise DownloadError('Artifact verification failed.')
        return manifest
    except (OSError, sqlite3.Error):
        raise DownloadError('Dataset is unavailable.') from None
