from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from drift_data.option_import import catalog, save_examples
from drift_data.option_report import comparison_view, html_report, recipe


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        save_examples(self.root)
        ids = {item["source"]: item["id"] for item in catalog(self.root)}
        self.report = comparison_view(self.root, ids["Synthetic A"], ids["Synthetic B"])

    def test_private_report_escapes_evidence_and_recipe_contains_only_pins(self):
        secret = '/Users/private/input.csv?apiKey=credential<script>alert(1)</script>'
        self.report["rows"][0]["sources"][0] = secret
        self.report["metadata"]["filters"][0] = {"symbol": secret}
        html = html_report(self.report)
        self.assertIn("6.15", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn('id="inputs"', html)
        portable = recipe(self.root, self.report)
        for value in ("credential", "TEST", "/Users", "6.15", "prices:2", "2025-01", "script>"):
            self.assertNotIn(value, json.dumps(portable))
        self.assertNotEqual(portable["inputs"]["baseline"], portable["inputs"]["candidate"])
        self.assertEqual(portable["rules"]["tolerance"], "0")
