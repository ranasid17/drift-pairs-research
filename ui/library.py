"""Bounded reads from the catalog of published daily downloads."""
from contextlib import closing
from pathlib import Path
import json
import re
import sqlite3

import pyarrow.parquet as pq

from .download_store import DownloadError, read_download

PAGE_SIZE = 100
# Even five calendar years of daily bars cannot exceed this row cap.
FULL_VIEW_LIMIT = 2000


class DatasetNotFound(LookupError):
    pass


def identifier(value):
    if not isinstance(value, str) or re.fullmatch(r'[a-f0-9]{64}', value) is None:
        raise ValueError('Invalid dataset identifier.')
    return value


def catalog(root, cursor=None, ticker=None):
    base = Path(root) / 'downloads' / 'v1'
    db_path = base / 'catalog.sqlite3'
    if any(p.is_symlink() for p in (base.parent, base, db_path)):
        raise DownloadError('Invalid catalog.')
    if not db_path.exists():
        return {'items': [], 'next_cursor': None}
    if cursor:
        identifier(cursor)
    if ticker and not re.fullmatch(r'[A-Z0-9.\-]{1,16}', ticker):
        raise ValueError('Invalid ticker filter.')
    try:
        with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as db:
            rows = db.execute('SELECT id FROM datasets WHERE id > ? ORDER BY id LIMIT 51',
                              (cursor or '',)).fetchall()
        items = []
        for (dataset_id,) in rows[:50]:
            try:
                metadata = dataset(root, dataset_id)
            except DownloadError:
                items.append({'id': dataset_id, 'unavailable': True})
                continue
            if not ticker or ticker in metadata['ticker']:
                items.append(metadata)
        return {'items': items, 'next_cursor': rows[49][0] if len(rows) > 50 else None}
    except (sqlite3.Error, OSError):
        raise DownloadError('Catalog unavailable.') from None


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
    return {'id': dataset_id, 'ticker': manifest['ticker'], 'start': manifest['start'],
            'end': manifest['end'], 'observed_start': manifest['observed_start'],
            'observed_end': manifest['observed_end'], 'row_count': manifest['row_count'],
            'acquired_at': max(manifest['retrieved_at'], default=None),
            'coverage': coverage, 'page_count': len(manifest['page_fingerprints']),
            'parquet_hash': manifest['parquet_hash'], 'daily_contract': manifest['daily_contract']}


def bars(root, dataset_id, offset=0, *, full=False):
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid offset.')
    info = dataset(root, dataset_id)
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
