from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest

from drift_data.option_input import Bar, ContractDay, Evidence, from_file_rows
from drift_data.option_health import health


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.day = ContractDay("TEST", date(2025,1,2), date(2025,1,17), "call", Decimal(95))
        self.bar = Bar(*map(Decimal, ("6","7","5","6.10")), 0, "prices:2")

    def test_late_listing_and_prices_have_unknown_denominator(self):
        rows = [Evidence(self.day, self.bar), Evidence(replace(self.day, session=date(2025,1,3)), None, "listings:2")]
        report = health(from_file_rows(b'', rows, session_rule="America/New_York"))
        self.assertIsNone(report["selected"])
        self.assertIsNone(report["successful"])
        self.assertEqual(report["rows"][0]["issues"], ["Zero reported volume"])
        self.assertEqual(report["outcomes"], {"unknown":2})

    def test_invalid_terms_sessions_duplicates_and_exclusions(self):
        day = replace(self.day, session=date(2025,1,1), expiration=date(2024,12,31))
        row = Evidence(day, replace(self.bar, volume=-1, high=Decimal(3)))
        rows = [row, replace(row,key=replace(day,contract_id='other'))]
        dataset = from_file_rows(b'',rows,session_rule="America/New_York")
        rejected = [{"source_ref":"prices:4","reason":"Invalid date"}]
        report = health(dataset, rejected)
        self.assertEqual(report["rejected"], rejected)
        self.assertCountEqual(report["rows"][0]["issues"], [
            "Negative volume","Invalid OHLC range","Outside XNYS trading sessions",
            "Conflicting contract terms","Session after expiry"])

    def test_reference_outcomes(self):
        states = ["observed"]*5 + ["no_bar_returned","not_entitled","interrupted"]
        rows = [Evidence(replace(self.day,strike=Decimal(i+1)), self.bar if i<5 else None,
                         request_status=state) for i,state in enumerate(states)]
        source = from_file_rows(b'',rows)
        report = health(replace(source,selection=b'{"selected":[1,2,3,4,5,6,7,8]}'))
        self.assertEqual((report["successful"],report["prices"],report["selected"]), (6,5,8))
        self.assertEqual(report["outcomes"],dict(observed=5,empty=1,denied=1,interrupted=1))

    def test_saved_import_parity(self):
        from importlib.util import find_spec
        if find_spec("drift_data.option_example") is None:
            self.skipTest("Requires the M2 example")
        from drift_data.option_import import catalog, save_examples
        from drift_data.option_health import saved_health
        from drift_data.cli import main
        from contextlib import redirect_stdout
        import io
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_examples(root)
            for item in catalog(root):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["options-health", "--workspace", tmp, "--id", item["id"]]), 0)
                report = json.loads(output.getvalue())
                self.assertEqual(report, saved_health(root, item["id"]))
                self.assertEqual(report["prices"], item["prices"])
                if item["source"] == "Synthetic A":
                    self.assertEqual(report["outcomes"]["denied"], 1)
                    self.assertEqual(report["outcomes"]["interrupted"], 1)
                if item["source"].endswith("only"):
                    self.assertIsNone(report["selected"])
