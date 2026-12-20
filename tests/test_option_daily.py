from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from drift_data.option_audit import audit
from drift_data.option_download import cancel, run, start
from drift_data.option_plan import save_plan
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
