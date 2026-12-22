from dataclasses import FrozenInstanceError
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import unittest

from drift_data.option_input import Bar, ContractDay, Evidence, from_file_rows


class InputTests(unittest.TestCase):
    def test_prices_alone_have_no_listing_or_request_evidence(self):
        original = b"6.100000000001\r\n"
        close = Decimal(original.decode().strip())
        published = datetime.fromisoformat("2025-01-04T00:00:00Z")
        imported = datetime.fromisoformat("2026-01-04T00:00:00Z")
        day = ContractDay("TEST", date(2025, 1, 2), date(2025, 1, 17), "call", Decimal(95))
        rows = [Evidence(day, Bar(Decimal(6), Decimal(7), Decimal(5), close, 3, "prices:2",
                                  published_at=published))]
        dataset = from_file_rows(original, rows, imported_at=imported)
        rows.clear()
        row, = dataset.rows
        self.assertEqual(row.bar.close, close)
        self.assertEqual(row.bar.published_at, published)
        self.assertEqual(dataset.imported_at, imported)
        self.assertEqual(dataset.file_hashes, (("prices", sha256(original).hexdigest()),))
        self.assertIsNone(dataset.selection)
        self.assertIsNone(dataset.price_basis)
        self.assertIsNone(dataset.session_rule)
        self.assertIsNone(row.listing_ref)
        self.assertIsNone(row.request_status)
        with self.assertRaises(FrozenInstanceError):
            row.bar.close = Decimal(7)
