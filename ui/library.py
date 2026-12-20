"""Bounded reads from the catalog of published daily downloads."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import csv
import io
import json
import re
import sqlite3

import pyarrow.parquet as pq

from drift_data.storage.store import digest

from .download_store import DownloadError, read_catalog_manifest, read_download

PAGE_SIZE = 100
# Even five calendar years of daily bars cannot exceed this row cap.
FULL_VIEW_LIMIT = 2000


class DatasetNotFound(LookupError):
    pass


def identifier(value):
    if not isinstance(value, str) or re.fullmatch(r'[a-f0-9]{64}', value) is None:
        raise ValueError('Invalid dataset identifier.')
    return value


CATALOG_PAGE_SIZE = 50
UNDATED = datetime.min.replace(tzinfo=timezone.utc)


def acquisition_time(manifest):
    """Normalize acquisition times before comparing offsets or fractional seconds."""
    times = []
    for value in manifest['retrieved_at']:
        instant = datetime.fromisoformat(value)
        if instant.tzinfo is None:
            raise ValueError('Acquisition time has no offset.')
        times.append(instant.astimezone(timezone.utc))
    return max(times, default=UNDATED)


def catalog(root, cursor=None, ticker=None, basis=None, coverage=None):
    base = Path(root) / 'downloads' / 'v1'
    db_path = base / 'catalog.sqlite3'
    if basis not in (None, 'raw', 'split-adjusted') or coverage not in (None, 'empty', 'partial', 'complete'):
        raise ValueError('Invalid library filter.')
    if cursor is not None:
        identifier(cursor)
    if ticker and not re.fullmatch(r'[A-Z0-9.\-]{1,16}', ticker):
        raise ValueError('Invalid ticker filter.')
    if any(p.is_symlink() for p in (base.parent, base, db_path, base / 'datasets')):
        raise DownloadError('Invalid catalog.')
    if not db_path.exists():
        return {'items': [], 'next_cursor': None}
    try:
        entries = []
        with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as db:
            for dataset_id, manifest_hash in db.execute('SELECT id, manifest_hash FROM datasets'):
                identifier(dataset_id)
                try:
                    manifest = read_catalog_manifest(base / 'datasets' / dataset_id, dataset_id, manifest_hash)
                    symbol = manifest['ticker']
                    if not isinstance(symbol, str):
                        raise ValueError('Invalid catalog ticker.')
                    if ticker and ticker not in symbol:
                        continue
                    acquired = acquisition_time(manifest)
                    if basis and manifest['adjusted'] != (basis == 'split-adjusted'):
                        continue
                    if coverage:
                        target = base / 'datasets' / dataset_id / 'coverage.json'
                        if target.is_symlink():
                            continue
                        payload = target.read_bytes()
                        if digest(payload) != manifest['coverage_hash'] or json.loads(payload)['outcome'] != coverage:
                            continue
                except (OSError, DownloadError, KeyError, TypeError, ValueError, OverflowError):
                    # Unknown metadata is only shown in the unfiltered catalog.
                    if not (ticker or basis or coverage):
                        entries.append((UNDATED, dataset_id, None))
                    continue
                entries.append((acquired, dataset_id, symbol))
    except (sqlite3.Error, OSError):
        raise DownloadError('Catalog unavailable.') from None

    # Python's sort is stable, so equal acquisition times retain ascending IDs.
    entries.sort(key=lambda item: item[1])
    entries.sort(key=lambda item: item[0], reverse=True)
    offset = 0
    if cursor:
        for index, (_, dataset_id, _) in enumerate(entries):
            if dataset_id == cursor:
                offset = index + 1
                break
        else:
            raise ValueError('Catalog changed. Search again.')
    page = entries[offset:offset + CATALOG_PAGE_SIZE + 1]
    items = []
    for _, dataset_id, symbol in page[:CATALOG_PAGE_SIZE]:
        try:
            if symbol is None:
                raise DownloadError('Dataset is unavailable.')
            items.append(dataset(root, dataset_id))
        except (DownloadError, DatasetNotFound):
            items.append({'id': dataset_id, 'ticker': symbol, 'unavailable': True})
    return {'items': items, 'next_cursor': items[-1]['id'] if len(page) > CATALOG_PAGE_SIZE else None}


def dataset(root, dataset_id):
    identifier(dataset_id)
    db_path = Path(root) / 'downloads' / 'v1' / 'catalog.sqlite3'
    if not db_path.exists():
        raise DatasetNotFound()
    if any(p.is_symlink() for p in (db_path.parent.parent, db_path.parent, db_path)):
        raise DownloadError('Invalid catalog.')
    try:
        with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as db:
            if not db.execute('SELECT 1 FROM datasets WHERE id=?', (dataset_id,)).fetchone():
                raise DatasetNotFound()
    except sqlite3.Error:
        raise DownloadError('Catalog unavailable.') from None
    manifest = read_download(root, dataset_id)
    target = Path(root) / 'downloads' / 'v1' / 'datasets' / dataset_id
    coverage = json.loads((target / 'coverage.json').read_bytes())
    acquired = acquisition_time(manifest)
    return {'id': dataset_id, 'ticker': manifest['ticker'], 'start': manifest['start'],
            'end': manifest['end'], 'adjusted': manifest['adjusted'], 'observed_start': manifest['observed_start'],
            'observed_end': manifest['observed_end'], 'row_count': manifest['row_count'],
            'parent_id': manifest.get('parent_id'), 'update_mode': manifest.get('update_mode'),
            'acquired_at': acquired.isoformat() if acquired != UNDATED else None,
            'coverage': coverage, 'page_count': len(manifest['page_fingerprints']),
            'parquet_hash': manifest['parquet_hash'], 'daily_contract': manifest['daily_contract']}


def bars(root, dataset_id, offset=0, *, full=False):
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid offset.')
    return _read_bars(root, dataset(root, dataset_id), offset, full)


def _read_bars(root, info, offset, full):
    dataset_id = info['id']
    if full and info['row_count'] > FULL_VIEW_LIMIT:
        raise DownloadError('Saved dataset exceeds the full view limit.')
    limit = FULL_VIEW_LIMIT + 1 if full else PAGE_SIZE
    path = Path(root) / 'downloads' / 'v1' / 'datasets' / dataset_id / 'bars.parquet'
    rows, skipped = [], 0
    columns = ['session_date', 'open', 'high', 'low', 'close', 'volume']
    for batch in pq.ParquetFile(path).iter_batches(batch_size=PAGE_SIZE, columns=columns):
        if skipped + batch.num_rows <= offset:
            skipped += batch.num_rows
            continue
        chunk = batch.to_pylist()
        rows.extend(chunk[max(0, offset-skipped):limit-len(rows)+max(0, offset-skipped)])
        skipped += batch.num_rows
        if len(rows) >= limit:
            break
    if full and len(rows) != info['row_count']:
        raise DownloadError('Saved row count failed verification.')
    for row in rows:
        row['session_date'] = row['session_date'].isoformat()
        for key in ('open', 'high', 'low', 'close', 'volume'):
            row[key] = str(row[key]) if row[key] is not None else None
    next_offset = offset + len(rows)
    return {'items': rows, 'next_offset': next_offset if next_offset < info['row_count'] else None}


def remove(root, dataset_id):
    """Unpublish atomically. Immutable files and attempt evidence stay private."""
    dataset(root, dataset_id)
    path = Path(root) / 'downloads/v1/catalog.sqlite3'
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db, db:
            if db.execute('DELETE FROM datasets WHERE id=?', (dataset_id,)).rowcount != 1:
                raise DatasetNotFound()
    except sqlite3.Error:
        raise DownloadError('Catalog unavailable.') from None


def csv_export(root, info):
    rows = _read_bars(root, info, 0, True)['items']
    basis = 'split-adjusted' if info['adjusted'] else 'raw'
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    columns = ('session_date', 'open', 'high', 'low', 'close', 'volume')
    writer.writerow((*columns, 'ticker', 'price_basis', 'dataset_id'))
    for row in rows:
        writer.writerow((*(row[key] for key in columns), info['ticker'], basis, info['id']))
    return stream.getvalue().encode('utf-8-sig')
