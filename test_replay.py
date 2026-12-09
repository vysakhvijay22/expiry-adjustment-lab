from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from market import demo, fetch_upstox
from replay import ADJUST, CLOSE, HOLD, MINUTE, compare
from report import write_report


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.spot, self.market, self.setup, self.entry, self.exit = demo()

    def run_trade(self):
        return compare(self.spot, self.market, self.setup, self.entry, self.exit)

    def test_three_policies_share_entry_and_use_the_next_open(self):
        trade = self.run_trade()
        hold, close, adjust = trade.results
        self.assertEqual([item.name for item in trade.results], [HOLD, CLOSE, ADJUST])
        self.assertEqual(hold.fills[:4], close.fills[:4])
        self.assertEqual(hold.fills[:4], adjust.fills[:4])
        self.assertEqual(trade.action_time, trade.touch + MINUTE)
        self.assertEqual(close.fills[4].time, trade.action_time)
        moves = adjust.fills[4:6]
        self.assertEqual(
            [(fill.action, fill.strike, fill.kind, fill.lots) for fill in moves],
            [("Buy", self.setup.short_put, "PE", 1), ("Sell", self.setup.short_call, "PE", 1)],
        )
        for fill in moves:
            opening = self.market[fill.strike, fill.kind][trade.action_time].open
            change = self.setup.slippage if fill.action == "Buy" else -self.setup.slippage
            self.assertAlmostEqual(fill.price, opening + change)

    def test_cash_reconciles_with_each_leg_and_flat_fees(self):
        for result in self.run_trade().results:
            cash = Decimal("0")
            for fill in result.fills:
                sign = 1 if fill.action == "Sell" else -1
                cash += sign * fill.lots * self.setup.lot_size * Decimal(str(fill.price))
                cash -= Decimal(str(fill.fee))
            self.assertAlmostEqual(result.cash, float(cash))
            self.assertEqual(result.position, {})
            self.assertEqual(result.marks[-1], result.cash)

    def test_no_touch_makes_all_three_runs_identical(self):
        for stamp, candle in self.spot.items():
            self.spot[stamp] = replace(candle, high=25050, low=24950)
        trade = self.run_trade()
        self.assertIsNone(trade.touch)
        self.assertEqual(trade.results[0].fills, trade.results[1].fills)
        self.assertEqual(trade.results[1].fills, trade.results[2].fills)

    def test_both_shorts_in_one_candle_cannot_be_ordered(self):
        self.spot[self.entry] = replace(self.spot[self.entry], high=25101, low=24899)
        with self.assertRaisesRegex(ValueError, "Both shorts"):
            self.run_trade()

    def test_illiquid_adjustment_does_not_create_an_imaginary_fill(self):
        when = self.run_trade().action_time
        contract = (self.setup.short_call, "PE")
        self.market[contract][when] = replace(self.market[contract][when], volume=0)
        with self.assertRaisesRegex(ValueError, "no usable .* fill"):
            self.run_trade()

    def test_illiquid_mark_leaves_a_gap(self):
        moment = self.entry + MINUTE
        contract = (self.setup.short_call, "CE")
        self.market[contract][moment] = replace(self.market[contract][moment], volume=0)
        self.assertIsNone(self.run_trade().results[0].marks[1])

    def test_missing_spot_candle_stops_the_run(self):
        del self.spot[self.entry + MINUTE]
        with self.assertRaisesRegex(ValueError, "Missing spot candle"):
            self.run_trade()

    def test_report_replays_the_same_number_of_bars(self):
        trade = self.run_trade()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "replay.html"
            write_report(path, "Synthetic NIFTY session", self.setup, trade)
            html = path.read_text()
        payload = html.split("const data = ", 1)[1].split(";\n", 1)[0]
        chart = json.loads(payload)
        self.assertEqual(len(chart["times"]), len(trade.times))
        self.assertEqual(len(chart["policies"]), 3)
        self.assertIn("Synthetic NIFTY session", html)

    def test_broker_adapter_reads_all_six_contracts(self):
        expiry = self.exit.date()
        rows = [[self.entry.isoformat(), 1, 2, 1, 2, 10, 0]]
        client = SimpleNamespace(
            get_expired_contracts=lambda key, expiry: [
                SimpleNamespace(strike=strike, option_type=kind, instrument_key=f"{strike}{kind}")
                for strike, kind in self.setup.contracts
            ],
            get_index_candles=lambda key, interval, start, end: rows,
            get_expired_option_candles=lambda key, interval, start, end: rows,
        )
        spot, market = fetch_upstox(client, "NIFTY", expiry, expiry, expiry, self.setup)
        self.assertEqual(market.keys(), self.setup.contracts)
        self.assertEqual(spot[self.entry].close, 2)
        self.assertTrue(all(series[self.entry].volume == 10 for series in market.values()))

    def test_overnight_touch_waits_for_the_next_session_open(self):
        second_day = self.entry + timedelta(days=1)
        for minute in range(361):
            moment = second_day.replace(hour=9, minute=15) + minute * MINUTE
            self.spot[moment] = self.spot[self.entry]
            for series in self.market.values():
                series[moment] = series[self.entry]
        entry = self.entry.replace(hour=15, minute=29)
        self.spot[entry] = replace(self.spot[self.entry], high=25105)
        for series in self.market.values():
            series[entry] = series[self.entry]
        trade = compare(self.spot, self.market, self.setup, entry, self.exit + timedelta(days=1))
        self.assertEqual(trade.touch, entry)
        self.assertEqual(trade.action_time, second_day.replace(hour=9, minute=15))
