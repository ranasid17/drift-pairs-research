from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from drift_data.option_compare import compare, saved_comparison
from drift_data.option_example import examples
from drift_data.option_import import catalog, inspect_files, save_examples
from drift_data.storage.store import canonical


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.prices = [inspect_files(files)[0] for files in examples()]

    def test_saved_revisions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_examples(root)
            ids = {r["source"]: r["id"] for r in catalog(root)}
            report = saved_comparison(root, ids["Synthetic A"], ids["Synthetic B"])
            self.assertEqual(report["overlap"], 8)
            self.assertEqual(report["counts"], {"Revised": 1, "Added": 1, "Unpriced": 2,
                             "Unchanged": 4, "Coverage changes": 1, "Listing changes": 0})
            revised, = [r for r in report["rows"] if r["status"] == "Revised"]
            self.assertEqual([bar["close"] for bar in revised["bars"]], ["6.10", "6.15"])
            self.assertEqual(revised["reason"], "close")
            self.assertEqual(compare(self.b, self.a)["counts"]["Removed"], 1)

    def test_exact_decimal_matching_and_omissions(self):
        row = self.a.rows[0]
        changed = replace(row, key=replace(row.key, strike=Decimal("95.00")),
                          bar=replace(row.bar, close=Decimal("6.100000000001")))
        result = compare(self.a, replace(self.a, rows=(changed,)))
        self.assertEqual(result["counts"]["Revised"], 1)
        self.assertEqual(result["counts"]["Outside overlap"], 7)
        self.assertNotIn("Removed", result["counts"])
        for change in [dict(underlying="ABC"), dict(right="put", strike=Decimal("95.000000000001"))]:
            other = replace(row, key=replace(row.key, **change))
            self.assertEqual(compare(self.a, replace(self.a, rows=(other,)))["overlap"], 0)

    def test_unresolved_ambiguous_and_incompatible(self):
        self.assertEqual(compare(self.a, self.prices)["counts"]["Unresolved"], 5)
        duplicate = replace(self.b, rows=self.b.rows + self.b.rows[:1])
        self.assertEqual(compare(self.a, duplicate)["counts"]["Ambiguous"], 1)
        for field, value in [("session_rule", None), ("price_basis", "adjusted"),
                             ("price_kind", "midpoint"), ("adjustments", b'[{}]')]:
            other = replace(self.b, **{field: value})
            self.assertEqual(compare(self.a, other)["counts"]["Incompatible"], 8)

    def test_contract_terms_and_filter_scope(self):
        row = self.a.rows[0]
        key = replace(row.key, contract_id="id")
        row = replace(row, key=key, listing_ref="one/ref")
        term = dict(snapshot_id="one", contract_id="id", ticker="O:TEST250117C00095000",
                    underlying="TEST", expiration="2025-01-17", exercise_style="american",
                    shares_per_contract="100", additional_underlyings=None, correction=None)
        base = replace(self.a, source="job", adjustment_status="not_applicable", rows=(row,), contracts=canonical([term]),
                       selection=canonical({"filters": {"right": "call"}}))
        other = replace(base, selection=canonical({"filters": {"right": "both"}}))
        result = compare(base, other)
        self.assertEqual(result["counts"]["Unchanged"], 1)
        self.assertNotEqual(*result["metadata"]["filters"])
        for change in [dict(shares_per_contract="50"), dict(additional_underlyings=[{}]),
                       dict(exercise_style="european"), dict(correction=1)]:
            candidate = replace(other, contracts=canonical([term | change]))
            self.assertNotIn("Unchanged", compare(base, candidate)["counts"])
