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

    def test_replay_in_a_fresh_library_and_reject_incompatible_inputs(self):
        from copy import deepcopy
        from drift_data.option_report import ReplayError, replay
        original = recipe(self.root, self.report)
        with TemporaryDirectory() as tmp:
            second = Path(tmp)
            save_examples(second)
            ids = {item["source"]: item["id"] for item in catalog(second)}
            pair = (ids["Synthetic A"], ids["Synthetic B"])
            # This recipe was exported on macOS. CI replays the same bytes on Linux.
            fixture = Path(__file__).with_name("option-example-recipe.json").read_text()
            actual = replay(second, *pair, fixture)
            self.assertEqual(json.loads(fixture), original)
            self.assertEqual(actual["rows"], self.report["rows"])
            with self.assertRaisesRegex(ReplayError, "Input or selection"):
                replay(second, *reversed(pair), json.dumps(original))
            for field in ("comparison", "schema", "calendar_version", "tolerance"):
                altered = deepcopy(original)
                altered["rules"][field] = "other"
                with self.assertRaisesRegex(ReplayError, "Rules, schema or calendar"):
                    replay(second, *pair, json.dumps(altered))
            with self.assertRaisesRegex(ReplayError, "recorded findings"):
                replay(second, *pair, json.dumps(dict(original, result_sha256="0" * 64)))
            for invalid in ('{"x":1,"x":2}', 'x' * 4097, '[]', '{"rules": NaN}', '{'):
                with self.assertRaises(ReplayError):
                    replay(second, *pair, invalid)

    def test_altered_csv_is_a_different_revision_even_when_values_match(self):
        from drift_data.option_example import examples
        from drift_data.option_import import inspect_files, save
        from drift_data.option_report import ReplayError, replay
        def imported(prices):
            files = {"prices": prices}
            return save(self.root, files, inspect_files(files)[1])
        data = next(examples())["prices"]
        first = imported(data)
        second = imported(data.replace(b"6.10", b"6.100"))
        candidate = self.report["datasets"][1]
        original = recipe(self.root, comparison_view(self.root, first, candidate))
        with self.assertRaisesRegex(ReplayError, "Input or selection"):
            replay(self.root, second, candidate, json.dumps(original))
        self.assertEqual(replay(self.root, first, candidate, json.dumps(original))["counts"]["Unresolved"], 5)
