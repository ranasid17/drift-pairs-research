import hashlib
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from drift_data.option_audit import audit
from drift_data.option_download import cancel, run, start
from drift_data.option_plan import save_plan
from drift_data.option_input import from_bundle, from_job
from drift_data.option_health import saved_health
from drift_data.option_export import export_bundle, open_bundle
from drift_data.options import Selection, acquire
from drift_data.provider.aggregate_contract import NY
from drift_data.provider.auth import Credential
from drift_data.provider.errors import ProviderError
from drift_data.provider.http import Response
from drift_data.schemas import ContractError
from drift_data.storage.store import StorageError
from test_options import response

EXPIRY = date(2025, 12, 19)
BEFORE = date(2025, 12, 4)
AFTER = date(2025, 12, 5)


def contract(strike, symbol="XLE", right="call"):
    code = "C" if right == "call" else "P"
    return dict(underlying_ticker=symbol, expiration_date=str(EXPIRY), contract_type=right,
                strike_price=strike, shares_per_contract=100, exercise_style="american",
                ticker=f"O:{symbol}251219{code}{round(strike * 1000):08d}")


def price(row, day):
    stamp = int(datetime(day.year, day.month, day.day, tzinfo=NY).timestamp()) * 1000
    return response([dict(t=stamp, o=1, h=2, l=1, c=2, v=100, n=4, vw=1.5)],
                    ticker=row["ticker"], adjusted=False)


class DailyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = SimpleNamespace(data_root=self.root)
        self.adapter = Mock()
        self.options = dict(adapter=self.adapter, credential=Credential("fixture-key"), online=True)
        self.enterContext(patch("drift_data.options.OptionTransport._wait"))
        self.enterContext(patch("drift_data.options.freeze",
                                return_value={"sessions": [{"date": str(d)} for d in (BEFORE, AFTER)]}))

    def chain(self, day, *rows):
        self.adapter.send.return_value = response(list(rows))
        selection = Selection(rows[0]["underlying_ticker"], day, EXPIRY)
        result = acquire(self.root, selection, **self.options)
        self.assertEqual(result["status"], "observed")
        return result["snapshot"]

    def test_read_only_input_includes_unfinished_and_empty_days(self):
        old, new = contract(90), contract(45)
        plan = save_plan(self.root, [self.chain(BEFORE, old), self.chain(AFTER, new)])
        job = start(self.root, plan["plan"])["job"]
        self.adapter.send.side_effect = [price(old, BEFORE), response([], ticker=new["ticker"], adjusted=False)]
        run(self.root, job, limit=1, **self.options)
        partial = from_job(self.root, job)
        self.assertEqual(partial.rows[1].request_status, "incomplete")
        self.assertIsNone(partial.rows[1].retrieved_at)
        run(self.root, job, **self.options)
        local = from_job(self.root, job)
        imported = datetime.fromisoformat("2026-01-01T00:00:00+00:00")
        data = export_bundle(self.root, job)
        portable = from_bundle(data, imported_at=imported)
        from drift_data.option_import import safe_bundle
        self.assertEqual(safe_bundle(data), from_bundle(data))
        self.assertEqual(portable.imported_at, imported)
        self.assertEqual(portable.selection, local.selection)
        self.assertEqual(portable.adjustments, local.adjustments)
        self.assertIn("OCC 57734", saved_health(self.root, job)["rows"][0]["adjustments"])
        self.assertEqual(portable.contracts, local.contracts)
        self.assertEqual(portable.source_id, job)
        self.assertEqual(portable.file_hashes, (("bundle", hashlib.sha256(data).hexdigest()),))
        for a, b in zip(local.rows, portable.rows, strict=True):
            self.assertEqual((a.key, a.bar, a.listing_ref), (b.key, b.bar, b.listing_ref))
            self.assertTrue(a.retrieved_at)
            self.assertTrue(a.body_hash)
            self.assertIsNone(b.retrieved_at)
        self.assertEqual(portable.rows[0].key.session, BEFORE)
        self.assertIsNone(portable.rows[0].bar.published_at)
        self.assertEqual(portable.rows[1].request_status, "no_bar_returned")
        self.assertIsNone(portable.rows[1].bar)
        self.assertEqual(partial.rows[1].request_status, "incomplete")

        # Replay on a clean library with no job folder or provider credentials.
        import json
        from drift_data.option_import import inspect_files, save, save_examples
        from drift_data.option_report import comparison_view, recipe, replay
        example = save_examples(self.root)
        report = comparison_view(self.root, job, example)
        portable_recipe = recipe(self.root, report)
        with TemporaryDirectory() as tmp:
            other = Path(tmp)
            files = {"bundle": data}
            key = save(other, files, inspect_files(files)[1])
            # The original job and its own imported ZIP become one input after transfer.
            imported_key = save(self.root, files, inspect_files(files)[1])
            same = comparison_view(self.root, job, imported_key)
            identical = replay(other, key, key, json.dumps(recipe(self.root, same)))
            self.assertEqual(identical["counts"], same["counts"])
            result = replay(other, key, save_examples(other), json.dumps(portable_recipe))
            self.assertEqual(result["counts"], report["counts"])

    def test_partial_preview_stays_ineligible_after_job_finishes(self):
        from drift_data.option_import import save_examples
        from drift_data.option_report import comparison_view, recipe
        first, second = contract(80), contract(90)
        chain = self.chain(BEFORE, first, second)
        job = start(self.root, save_plan(self.root, [chain])["plan"])["job"]
        self.adapter.send.side_effect = [price(first, BEFORE), price(second, BEFORE)]
        run(self.root, job, limit=1, **self.options)
        example = save_examples(self.root)
        paused = comparison_view(self.root, job, example)
        self.assertEqual(paused["job_states"], ["paused", None])
        run(self.root, job, **self.options)
        with self.assertRaisesRegex(ContractError, "check overlap again"):
            recipe(self.root, paused)
        refreshed = comparison_view(self.root, job, example)
        self.assertEqual(refreshed["job_states"], ["complete", None])
        self.assertIn("bundle", recipe(self.root, refreshed)["inputs"]["baseline"]["files"])

    def test_split_pause_resume_reuse_and_refresh(self):
        old, new = contract(90), contract(45)
        chains = [self.chain(BEFORE, old), self.chain(AFTER, new)]
        plan = save_plan(self.root, chains)
        self.assertEqual(plan["requests"], 2)
        job = start(self.root, plan["plan"])["job"]
        self.adapter.send.side_effect = [price(old, BEFORE), response([], ticker=new["ticker"], adjusted=False)]
        self.assertEqual(run(self.root, job, limit=1, **self.options)["status"], "paused")
        self.assertEqual(audit(self.config, job)["capabilities"]["coverage"], "blocked")
        self.assertEqual(run(self.root, job, **self.options)["status"], "complete")
        report = audit(self.config, job)
        self.assertEqual(report, audit(self.config, job))
        self.assertEqual(report["capabilities"]["pricing"], "partial")
        self.assertEqual(report["option_coverage"][1]["status"], "no_bar_returned")
        self.assertEqual(report["option_daily_bars"][0]["volume_contracts"], 100)
        link, = report["option_adjustments"]
        self.assertEqual(link["before_id"], plan["tasks"][0]["contract_id"])
        self.assertEqual(link["after_id"], plan["tasks"][1]["contract_id"])
        self.assertEqual(link["premium_multiplier"], "100")
        self.assertEqual(start(self.root, plan["plan"], reuse=job)["completed"], 2)
        self.assertEqual(start(self.root, plan["plan"])["completed"], 0)
        self.assertEqual(self.adapter.send.call_count, 4)

    def test_portable_export_preserves_terms_and_split_outside_price_filter(self):
        old, new = contract(90.0), contract(45)
        unrelated = contract(91)
        chains = [self.chain(BEFORE, old), self.chain(AFTER, new, unrelated)]
        plan = save_plan(self.root, chains, strike_min="90")
        job = start(self.root, plan["plan"])["job"]
        with self.assertRaises(ContractError):
            export_bundle(self.root, job)
        self.adapter.send.side_effect = [price(old, BEFORE), response([], ticker=unrelated["ticker"], adjusted=False)]
        run(self.root, job, **self.options)
        bundle = export_bundle(self.root, job)
        self.assertEqual(bundle, export_bundle(self.root, job))
        moved = self.root.parent / (self.root.name + "-moved.zip")
        self.addCleanup(moved.unlink, missing_ok=True)
        moved.write_bytes(bundle)
        with patch("drift_data.option_export.Store", side_effect=AssertionError):
            manifest, tables = open_bundle(moved.read_bytes())
        self.assertEqual(manifest["audit"]["audit_hash"], audit(self.config, job)["audit_hash"])
        self.assertEqual(len(tables["option_listings"]), 3)
        self.assertEqual(len(tables["option_adjustments"]), 1)
        self.assertEqual(len(tables["option_daily_bars"]), 1)
        self.assertEqual(len(tables["option_coverage"]), 2)
        with ZipFile(moved) as archive:
            bars = pq.ParquetFile(BytesIO(archive.read("daily_bars.parquet"))).read()
            self.assertEqual(bars.schema.field("close").type, pa.decimal128(28, 12))
            self.assertEqual(bars.schema.field("session").type, pa.date32())
            self.assertEqual(bars.column("vwap")[0].as_py(), Decimal("1.5"))
            damaged = BytesIO()
            with ZipFile(damaged, "w") as output:
                for name in archive.namelist():
                    output.writestr(name, b"changed" if name == "coverage.parquet" else archive.read(name))
        for data in [bundle[:-32], damaged.getvalue()]:
            with self.assertRaises(ContractError):
                open_bundle(data)
        with patch("drift_data.option_export.encode", side_effect=OSError):
            with self.assertRaises(OSError):
                export_bundle(self.root, job)
        self.assertEqual(export_bundle(self.root, job), bundle)

    def test_filters_denial_retry_and_control(self):
        row = contract(110, "XOM", "put")
        snapshot = self.chain(AFTER, row, contract(110, "XOM"), contract(120, "XOM", "put"))
        plan = save_plan(self.root, [snapshot], right="put", strike_max="110", expiry_min=str(EXPIRY))
        self.assertEqual(plan["contracts"], 1)
        job = start(self.root, plan["plan"])["job"]
        self.adapter.send.side_effect = [Response(403, {}, b'{"status":"NOT_ENTITLED"}'), price(row, AFTER)]
        with self.assertRaises(ProviderError):
            run(self.root, job)
        self.assertEqual(run(self.root, job, **self.options)["status"], "incomplete")
        report = audit(self.config, job)
        self.assertEqual(report["option_coverage"][0]["status"], "not_entitled")
        self.assertEqual(saved_health(self.root, job)["outcomes"], {"denied": 1})
        self.assertEqual(report["capabilities"]["adjustments"], "not_applicable")
        self.assertEqual(run(self.root, job, **self.options)["status"], "complete")
        self.assertEqual(audit(self.config, job)["capabilities"]["pricing"], "ready")

    def test_split_collision_detected_even_outside_filter(self):
        snapshots = [self.chain(BEFORE, contract(98.99), contract(99)), self.chain(AFTER, contract(49.5))]
        plan = save_plan(self.root, snapshots, strike_max="98.99")
        job = start(self.root, plan["plan"])["job"]
        report = audit(self.config, job)
        self.assertEqual(report["capabilities"]["adjustments"], "blocked")
        self.assertEqual(report["option_adjustments"], [])

        from drift_data.option_compare import saved_comparison
        from drift_data.option_import import inspect_files, save
        self.adapter.send.side_effect = [price(contract(98.99), BEFORE), price(contract(49.5), AFTER)]
        run(self.root, job, **self.options)
        files = {"bundle": export_bundle(self.root, job)}
        dataset, info = inspect_files(files)
        self.assertEqual(dataset.adjustment_status, "blocked")
        self.assertEqual(dataset.findings, from_job(self.root, job).findings)
        key = save(self.root, files, info)
        self.assertEqual(saved_health(self.root, key)["findings"], report["findings"])
        for left, right in [(job, key), (key, job), (key, key)]:
            comparison = saved_comparison(self.root, left, right)
            self.assertEqual(comparison["counts"]["Unresolved"], 2)
            for row in comparison["rows"]:
                self.assertEqual(row["bars"], [None, None])
                self.assertIn("Adjustment audit", row["reason"])

    def test_interruption_replays_only_unfinished_requests(self):
        first, second = contract(80), contract(90)
        chain = self.chain(BEFORE, first, second)
        job = start(self.root, save_plan(self.root, [chain])["plan"])["job"]
        self.adapter.send.side_effect = [price(first, BEFORE), KeyboardInterrupt(), price(second, BEFORE)]
        with self.assertRaises(KeyboardInterrupt):
            run(self.root, job, **self.options)
        self.assertEqual(run(self.root, job, **self.options)["completed"], 2)
        self.assertEqual(self.adapter.send.call_count, 4)
        self.assertEqual(len(audit(self.config, job)["option_daily_bars"]), 2)

    def test_partial_underlying_coverage_and_unsupported_deliverable(self):
        snapshot = self.chain(BEFORE, dict(contract(90), shares_per_contract=50))
        job = start(self.root, save_plan(self.root, [snapshot])["plan"])["job"]
        self.assertIn("Unsupported deliverable", saved_health(self.root, job)["rows"][0]["issues"])
        task = dict(id="day", symbol="XLE", endpoint="day", sessions=[{"date": str(BEFORE)}])
        diagnostic = {"missing": [str(BEFORE)]}
        state = {"partitions": {"day": dict(status="complete", diagnostic=diagnostic)}}
        with patch("drift_data.option_audit.read_state", return_value=({"tasks": [task]}, state)):
            report = audit(self.config, job, acquisition="fixture")
            self.assertEqual(report["capabilities"]["underlying_alignment"], "blocked")
            self.assertEqual(report["capabilities"]["adjustments"], "blocked")
            diagnostic["missing"] = []
            report = audit(self.config, job, acquisition="fixture")
            self.assertEqual(report["capabilities"]["underlying_alignment"], "ready")

    def test_limits_cancellation_and_plan_integrity(self):
        snapshot = self.chain(BEFORE, *(contract(i) for i in range(50, 99)))
        with self.assertRaises(ContractError):
            save_plan(self.root, [snapshot])
        with self.assertRaises(ContractError):
            save_plan(self.root, [snapshot, snapshot], strike_min="96")
        plan = save_plan(self.root, [snapshot], strike_min="96")
        job = start(self.root, plan["plan"])["job"]
        cancel(self.root, job)
        with self.assertRaises(StorageError):
            run(self.root, job, **self.options)
        (self.root / "options" / "plans" / plan["plan"]).write_text("{}")
        with self.assertRaises(ContractError):
            audit(self.config, job)
