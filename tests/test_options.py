from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from drift_data.cli import main
from drift_data.option_tables import validate_table
from drift_data.options import Selection, acquire, inspect
from drift_data.provider.auth import Credential
from drift_data.provider.errors import ProviderError
from drift_data.provider.http import Response
from drift_data.schemas import ContractError
from drift_data.storage.store import StorageError


DAY = date(2025, 12, 5)
CHAIN = Selection("XOM", DAY, DAY)
CALL = "O:XOM251205C00110000"
PROBE = Selection("XOM", DAY, DAY, CALL)
ROW = {"ticker": CALL, "underlying_ticker": "XOM", "strike_price": 110.0,
       "contract_type": "call", "expiration_date": str(DAY), "shares_per_contract": 100}
NEXT = "https://api.massive.com/v3/reference/options/contracts?cursor=page2"


def response(rows, **extra):
    body = {"status": "OK", "results": rows, **extra}
    return Response(200, {}, json.dumps(body).encode())


class Options(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        calendar = patch("drift_data.options.freeze", return_value={"sessions": [{"date": str(DAY)}]})
        calendar.start()
        self.addCleanup(calendar.stop)
        wait = patch("drift_data.options.OptionTransport._wait")
        wait.start()
        self.addCleanup(wait.stop)

    def fetch(self, selection, *responses):
        self.adapter = Mock()
        self.adapter.send.side_effect = responses
        return acquire(self.root, selection, online=True, credential=Credential("fake-test-key"),
                       adapter=self.adapter)

    def test_other_underlyings_preserve_identity_and_reject_foreign_contracts(self):
        for symbol, root in (("AAPL", "AAPL"), ("NVDA", "NVDA"), ("BRK.B", "BRKB"), ("ABC1", "ABC1")):
            with self.subTest(symbol=symbol):
                selection = Selection(symbol, DAY, DAY)
                row = dict(ROW, ticker=f"O:{root}251205C00110000",
                           underlying_ticker=symbol)
                result = self.fetch(selection, response([row]))
                self.assertEqual(result["status"], "observed")
                tables = inspect(self.root, selection, result["snapshot"], include_tables=True)
                self.assertEqual(tables["option_contracts"][0]["underlying"], symbol)
                with self.assertRaises(ContractError):
                    selection.match(CALL)
        for symbol in ("../AAPL", "aapl", "AAPL/../XOM", ""):
            with self.assertRaises(ValueError):
                Selection(symbol, DAY, DAY)

    def test_all_expirations_replay_and_filter(self):
        from drift_data.option_plan import save_plan, load_plan
        from drift_data.storage.store import Store
        selection = Selection("XOM", DAY, None)
        later = dict(ROW, ticker=CALL.replace("251205", "251219"), expiration_date="2025-12-19")
        result = self.fetch(selection, response([ROW], next_url=NEXT), response([later]))
        self.assertNotIn("expiration_date", self.adapter.send.call_args_list[0].args[0])
        chains = [result["snapshot"]]
        preview = save_plan(self.root, chains, expiries=["2025-12-19"])
        self.assertEqual([t["ticker"] for t in load_plan(Store(self.root), preview["plan"])["tasks"]],
                         [later["ticker"]])
        with self.assertRaises(ContractError):
            save_plan(self.root, chains, expiries=["2025-12-19"] * 2)
        failed = self.fetch(selection, response([ROW], next_url=NEXT), response([dict(later, ticker=CALL)]))
        self.assertEqual(failed["status"], "invalid_response")
        with self.assertRaises(StorageError):
            Store(self.root).read_snapshot(failed["snapshot"])

    def test_discovery_limit_boundaries(self):
        from datetime import timedelta
        from drift_data.option_plan import build

        expiry = "2026-03-20"
        def plan(days, count, dates=None, extra=False):
            def chain(store, index):
                selection = Selection("XOM", DAY + timedelta(days=index), None)
                rows = [dict(ticker=f"contract-{i}", strike="110", right="call",
                             expiration=expiry, contract_id=str(i))
                        for i in range(count + int(extra and index == 0))]
                if dates and index == 0:
                    rows[0]["expiration"] = dates[1]
                return selection, rows
            with patch("drift_data.option_plan.read_chain", side_effect=chain):
                return build(None, list(range(days)), expiries=dates or [expiry])

        self.assertEqual(len(plan(10, 48)["tasks"]), 480)
        with self.assertRaisesRegex(ContractError, "49 contracts"):
            plan(1, 49)
        with self.assertRaisesRegex(ContractError, "481 contract days"):
            plan(12, 40, extra=True)
        dates = [expiry, "2026-03-27"]
        self.assertEqual(len(plan(32, 1, dates)["tasks"]), 32)
        with self.assertRaisesRegex(ContractError, "no matches"):
            plan(1, 1, dates)
        with self.assertRaisesRegex(ContractError, "64 session"):
            plan(33, 1, dates)

    def test_dated_pagination_replay_integrity(self):
        put = dict(ROW, ticker=CALL.replace("C", "P"), contract_type="put")
        result = self.fetch(CHAIN, response([ROW], next_url=NEXT), response([put]))
        self.assertEqual(result["rows"], 2)
        first = self.adapter.send.call_args_list[0].args[0]
        self.assertIn("as_of=2025-12-05", first)
        self.assertIn("expired=false", first)
        snapshot = result["snapshot"]
        tables = inspect(self.root, CHAIN, snapshot, include_tables=True)
        self.assertEqual(tables["option_contracts"][0]["strike"], "110.0")
        self.assertIsNone(tables["option_contracts"][0]["correction"])
        self.assertEqual(tables["option_listings"][1]["contract_id"],
                         tables["option_contracts"][1]["contract_id"])
        with self.assertRaises(ContractError):
            inspect(self.root, PROBE, snapshot)
        archive = next((self.root / "raw" / snapshot).glob("*--*/*.gz"))
        archive.write_bytes(b"corrupt")
        with self.assertRaises(StorageError):
            inspect(self.root, CHAIN, snapshot)

    def test_incomplete_and_invalid_chains_never_publish(self):
        for pages in [
            [response([ROW], next_url=NEXT), Response(403, {}, b'{"status":"NOT_ENTITLED"}')],
            [response([ROW], next_url=NEXT), response([ROW])],
            [response([ROW], next_url=NEXT.replace("api.massive.com", "other.example"))],
            [response([ROW], next_url=NEXT + "&as_of=2025-12-01")],
            [response([dict(ROW, strike_price=109)])],
            [response([dict(ROW, underlying_ticker="XLE")])],
            [response([dict(ROW, expiration_date="2025-12-19")])],
        ]:
            result = self.fetch(CHAIN, *pages)
            self.assertNotIn(result["status"], ("observed", "empty"))
            with self.assertRaises(StorageError):
                inspect(self.root, CHAIN, result["snapshot"])

    def test_expiration_and_offline_boundary(self):
        after = Selection("XOM", DAY, date(2025, 12, 4))
        self.assertEqual(self.fetch(after, response([]))["status"], "empty")
        expired = dict(ROW, expiration_date="2025-12-04", ticker=CALL.replace("1205", "1204"))
        self.assertEqual(self.fetch(after, response([expired]))["status"], "invalid_response")
        with self.assertRaises(ProviderError):
            acquire(self.root, CHAIN)
        with patch("drift_data.options.resolve_credential") as resolve:
            self.assertEqual(main(["options", "--config", "configs/data_v1.toml",
                                   "--underlying", "XOM", "--session", str(DAY),
                                   "--expiry", str(DAY), "--snapshot", "../bad"]), 1)
            resolve.assert_not_called()

    def test_independent_bar_outcomes(self):
        bar = dict(o=1, c=2, h=3, l=1, v=12, t=1764910800000)
        for messages, expected in [
            ([response([bar], ticker=CALL, adjusted=False)], "observed"),
            ([response([], ticker=CALL, adjusted=False)], "empty"),
            ([response([bar], ticker=CALL, adjusted=True)], "invalid_response"),
            ([response([dict(bar, t=1764824400000)], ticker=CALL, adjusted=False)], "invalid_response"),
            ([Response(403, {}, b'{"status":"NOT_ENTITLED"}')], "entitlement_denied"),
            ([Response(503, {}, b"")] * 2, "retry_exhausted"),
        ]:
            self.assertEqual(self.fetch(PROBE, *messages)["status"], expected)
            self.assertIn("adjusted=false", self.adapter.send.call_args.args[0])

    def test_v1_contracts_and_unique_keys(self):
        common = dict(snapshot_id="snapshot", source_ref="page/1", schema_version=1)
        for name, values in {
            "option_daily_bars": dict(session=str(DAY), contract_id="id", timestamp_ms=1764910800000,
                                      adjusted=False, open="1", high="2", low="1", close="2",
                                      volume_contracts=1, trade_count=None, vwap=None),
            "option_coverage": dict(session=str(DAY), ticker=CALL, status="no_bar_returned"),
            "option_adjustments": dict(before_id="a", after_id="b", effective_date=str(DAY),
                                       strike_divisor="2", contract_factor="2", premium_multiplier="100",
                                       deliverable="100 XLE shares", memo="57734"),
        }.items():
            row = json.loads(json.dumps({**common, **values}))
            validate_table(name, [row])
            with self.assertRaises(ContractError):
                validate_table(name, [row, row])
            with self.assertRaises(ContractError):
                validate_table(name, [dict(row, schema_version=2)])
