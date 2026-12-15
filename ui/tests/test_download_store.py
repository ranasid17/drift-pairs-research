"""Fixture-backed daily publication checks."""
from datetime import date, datetime, timezone
from decimal import Decimal
from drift_data.provider.sanitize import RawNumber
from ui.download_store import _number
from drift_data.provider.aggregate_contract import daily_label
from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from zoneinfo import ZoneInfo

from test_provider_adapter import ProviderTests, reference, response, module
import pyarrow.parquet as pq
from ui.download_store import DownloadError, publish_download, verify_download, read_download
from unittest.mock import patch


def result_fixture(days=None, extra=None):
    days = days if days is not None else [2, 3, 6, 7, 10]
    rows = []
    for day in days:
        millis = int(datetime(2025, 1, day, tzinfo=ZoneInfo('America/New_York')).timestamp() * 1000)
        rows.append({'t': millis, 'o': 100, 'h': 103, 'l': 99, 'c': 101, 'v': 1200})
    if extra:
        rows.extend(extra(rows))
    client, _ = ProviderTests().client([reference(), response({'status': 'OK', 'ticker': 'AAPL', 'adjusted': False, 'results': rows})])
    return client.fetch(module.DailyRequest('AAPL', date(2025, 1, 2), date(2025, 1, 10)))


class DownloadTests(unittest.TestCase):
    def test_publish_retry_coverage_and_corruption(self):
        with tempfile.TemporaryDirectory() as root:
            result = result_fixture()
            identifier, coverage = publish_download(root, result)
            self.assertEqual(coverage['missing_sessions'], ['2025-01-08'])
            self.assertEqual(coverage['row_count'], 5)
            target = Path(root) / 'downloads/v1/datasets' / identifier
            self.assertEqual(pq.read_table(target / 'bars.parquet').num_rows, 5)
            self.assertEqual(verify_download(target)['dataset_id'], identifier)
            self.assertEqual(read_download(root, identifier)['dataset_id'], identifier)
            self.assertEqual(publish_download(root, result)[0], identifier)
            self.assertEqual(len(list((Path(root) / 'downloads/v1/attempts').iterdir())), 2)
            (target / 'bars.parquet').write_bytes(b'corrupt')
            with self.assertRaises(DownloadError):
                verify_download(target)
            with self.assertRaises(DownloadError):
                publish_download(root, result)

    def test_empty_duplicate_and_conflicting_rows(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(publish_download(root, result_fixture([]))[1]['outcome'], 'empty')
            self.assertEqual(publish_download(root, result_fixture([2], lambda rows: [dict(rows[0])]))[1]['row_count'], 1)
            with self.assertRaises(DownloadError):
                publish_download(root, result_fixture([2], lambda rows: [dict(rows[0], c=102)]))

    def test_interrupted_publish_does_not_register_and_can_retry(self):
        with tempfile.TemporaryDirectory() as root:
            result = result_fixture()
            with patch('ui.download_store.os.rename', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    publish_download(root, result)
            self.assertFalse((Path(root) / 'downloads/v1/catalog.sqlite3').exists())
            identifier, _ = publish_download(root, result)
            self.assertEqual(read_download(root, identifier)['dataset_id'], identifier)

    def test_retry_after_rename_before_catalog(self):
        with tempfile.TemporaryDirectory() as root:
            result = result_fixture()
            with patch('ui.download_store.sqlite3.connect', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    publish_download(root, result)
            self.assertFalse((Path(root) / 'downloads/v1/catalog.sqlite3').exists())
            identifier, _ = publish_download(root, result)
            self.assertEqual(read_download(root, identifier)['dataset_id'], identifier)

    def test_exact_decimals_and_daily_contract_transition(self):
        self.assertEqual(_number(RawNumber('101.120000000001')), Decimal('101.120000000001'))
        for value in ('1.0000000000001', '-1', '99999999999999999'):
            with self.subTest(value=value), self.assertRaises(DownloadError):
                _number(RawNumber(value))
        eastern = ZoneInfo('America/New_York')
        before = datetime(2026, 12, 4, 0, tzinfo=eastern).astimezone(timezone.utc)
        after = datetime(2026, 12, 6, 21, tzinfo=eastern).astimezone(timezone.utc)
        self.assertEqual(daily_label(before), '2026-12-04')
        self.assertEqual(daily_label(after), '2026-12-07')

    def test_incomplete_chain(self):
        with tempfile.TemporaryDirectory() as root:
            result = result_fixture()
            with self.assertRaises(DownloadError):
                publish_download(root, replace(result, pages=replace(result.pages, complete=False)))


if __name__ == '__main__':
    unittest.main()
