from datetime import date
from decimal import Decimal
import hashlib
import unittest
from unittest.mock import patch

from drift_data.option_csv import preview
from drift_data.schemas import ContractError

KEY = b"underlying,session,expiration,right,strike"
HEADER = KEY + b",open,high,low,close,volume\n"
CALL = b"TEST,2025-01-02,2025-01-17,call,95"
PUT = b"TEST,2025-01-03,2025-01-17,put,100"
ROW = CALL + b",6,7,5,6.100000000001,100\n"
RULES = dict(session_rule="America/New_York", price_basis="raw")


class PreviewTests(unittest.TestCase):
    def test_prices_alone(self):
        data = b"\xef\xbb\xbf" + HEADER + ROW
        result = preview(data, **RULES)
        row, = result.dataset.rows
        self.assertEqual(row.bar.close, Decimal("6.100000000001"))
        self.assertEqual(row.bar.source_ref, "prices:2")
        self.assertIsNone(row.listing_ref)
        self.assertIsNone(row.request_status)
        self.assertIsNone(result.dataset.imported_at)
        self.assertEqual(result.dataset.file_hashes, (("prices", hashlib.sha256(data).hexdigest()),))
        self.assertEqual(result, preview(data, **RULES))

    def test_dated_listings_do_not_imply_requests(self):
        listed = KEY + b"\n" + CALL + b".00\n" + PUT + b"\n"
        result = preview(HEADER + ROW, listings=listed, **RULES)
        self.assertEqual((result.price_count, result.listing_count), (1, 2))
        self.assertEqual((result.first_session, result.last_session), (date(2025, 1, 2), date(2025, 1, 3)))
        a, b = result.dataset.rows
        self.assertEqual(a.listing_ref, "listings:2")
        self.assertIsNone(b.bar)
        self.assertIsNone(b.request_status)
        self.assertEqual(len(result.dataset.file_hashes), 2)

    def test_duplicate_prices_reject_all_copies(self):
        result = preview(HEADER + ROW + ROW.replace(b"95,", b"95.0,") + ROW, **RULES)
        self.assertEqual(result.price_count, 0)
        self.assertIsNone(result.first_session)
        self.assertEqual([r.source_ref for r in result.rejected], ["prices:2", "prices:3", "prices:4"])

    def test_bad_rows_and_ignored_fields(self):
        invalid = [ROW.replace(b"2025-01-02", d) for d in (b"01/02/2025", b"2025-02-29", b"20250102")]
        invalid.extend([ROW.replace(b"6.100000000001", x) for x in (b"NaN", b"=1+1", b"0.1234567890123")])
        result = preview(HEADER + b"".join(invalid) + ROW + b"oops\n", **RULES)
        self.assertEqual(len(result.rejected), 7)
        self.assertEqual(result.price_count, 1)
        result = preview(HEADER.rstrip() + b",other\n" + ROW.rstrip() + b",=1+1\n", **RULES)
        self.assertEqual(result.unsupported, (("prices", "other"),))
        self.assertNotIn("=1+1", repr(result))

    def test_malformed_files_and_unsupported_conventions(self):
        for data in (b"", b"\xff", HEADER + b'"oops', HEADER.replace(b"open", b"close")):
            with self.subTest(data=data), self.assertRaises(ContractError):
                preview(data, **RULES)
        with self.assertRaises(ContractError):
            preview(HEADER, session_rule="UTC", price_basis="raw")

    def test_limits_and_cancellation_cover_both_files(self):
        with self.assertRaisesRegex(ContractError, "record too long"):
            preview(HEADER + b'"' + b'x\n' * 9000 + b'"', **RULES)
        with patch("drift_data.option_csv.MAX_BYTES", len(HEADER)), self.assertRaisesRegex(ContractError, "byte"):
            preview(HEADER, listings=KEY, **RULES)
        with patch("drift_data.option_csv.MAX_ROWS", 1), self.assertRaisesRegex(ContractError, "row limit"):
            preview(HEADER + ROW, listings=KEY + b"\n" + PUT, **RULES)
        with patch("drift_data.option_csv.monotonic", side_effect=[0, 6]), self.assertRaisesRegex(ContractError, "time"):
            preview(HEADER, **RULES)
        with self.assertRaisesRegex(ContractError, "cancelled"):
            preview(HEADER + ROW, cancelled=iter([False, False, True]).__next__, **RULES)
