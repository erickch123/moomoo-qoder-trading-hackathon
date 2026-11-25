#!/usr/bin/env python3
"""Offline rule tests — no moomoo CLI, no network, no account access.

  python3 -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import trading_job as job
import place_orders as po
import exit_monitor as em

ET = ZoneInfo("America/New_York")
CONFIG = {
    "starting_equity": 100000,
    "basket": [{"ticker": t} for t in ("US.AAPL", "US.COST", "US.TSLA", "US.JPM")],
    "ballast": ["US.JPM", "US.COST"],
}


def account(**over):
    base = {"net_assets": 100000.0, "long_market_value": 0.0}
    return base | over


def position(ticker, shares, value, entry=100.0):
    return {
        "ticker": ticker, "shares": shares, "avg_entry": entry,
        "current_price": value / shares if shares else 0.0, "market_value": value,
        "unrealized_pnl": 0.0, "stop_loss": None, "rating": None,
    }


def snapshot(price=350.0, mcap=3e12):
    return {"last_price": price, "total_market_val": mcap, "suspension": False}


def buy_order(**over):
    base = {
        "ticker": "US.AAPL", "qty": 10, "limit_price": 346.5,
        "stop": 339.5, "target": 360.8, "researcher_rating": "Overweight",
        "trend_score": 30, "flow_score": 20,
    }
    return base | over


def buy_ctx(**over):
    base = {
        "config": CONFIG,
        "basket": {b["ticker"] for b in CONFIG["basket"]},
        "snapshots": {"US.AAPL": snapshot()},
        "atr": {"US.AAPL": 9.16},
        "held": set(), "held_qty": {}, "held_value": {},
        "open_tickers": set(),
        "equity": 100000.0, "cash": 100000.0, "risk_budget": 1500.0,
    }
    return base | over


class PayloadTests(unittest.TestCase):
    def test_empty_payloads_are_empty(self):
        for raw in (None, {}, [], {"position_list": []}, {"a": [], "b": []}):
            self.assertTrue(job.is_empty_payload(raw))

    def test_list_rows_rejects_unknown_nonempty_payload(self):
        original = job.run_json
        try:
            job.run_json = lambda *a: {"unexpected": "shape"}
            with self.assertRaises(RuntimeError):
                job.list_rows("sim", "position")
            job.run_json = lambda *a: {"position_list": [{"code": "AAPL"}]}
            self.assertEqual(job.list_rows("sim", "position"), [{"code": "AAPL"}])
        finally:
            job.run_json = original

    def test_ticker_normalisation(self):
        self.assertEqual(job.normalise_ticker("TSLA"), "US.TSLA")
        self.assertEqual(job.normalise_ticker("US.TSLA"), "US.TSLA")
        self.assertEqual(job.ticker_of({"symbol": "COST"}), "US.COST")

    def test_build_orders_formats_side_and_timestamp(self):
        raw = [{"symbol": "AAPL", "side": 1, "qty": "57", "price": "346.50",
                "status": 2, "order_type": 1, "create_time": "1763996756000000"}]
        (order,) = job.build_orders(raw)
        self.assertEqual(order["ticker"], "US.AAPL")
        self.assertEqual(order["side"], "BUY")
        self.assertEqual(order["qty"], 57.0)
        self.assertEqual(order["order_type"], "Limit")
        self.assertEqual(order["status"], "Working")
        self.assertTrue(job.is_open_order(order))
        self.assertIn("-05:00", order["placed_at"])

    def test_terminal_and_filled_orders_are_not_open(self):
        raw = [
            {"symbol": "AAPL", "side": 1, "qty": "57", "cum_qty": "57", "status": 4, "order_type": 1},
            {"symbol": "COST", "side": 1, "qty": "18", "cum_qty": "0", "status": 5, "order_type": 1},
            {"symbol": "TSLA", "side": 1, "qty": "21", "cum_qty": "10", "status": 6, "order_type": 1},
        ]
        filled, cancelled, partial = job.build_orders(raw)
        self.assertFalse(job.is_open_order(filled))
        self.assertEqual(filled["status"], "Filled")
        self.assertFalse(job.is_open_order(cancelled))
        self.assertEqual(cancelled["status"], "Cancelled")
        self.assertTrue(job.is_open_order(partial))
        self.assertEqual(partial["status"], "Partially filled")


class EvaluateTests(unittest.TestCase):
    def test_clean_book_has_no_findings(self):
        book = [position("US.AAPL", 10, 3500), position("US.COST", 3, 3300),
                position("US.TSLA", 5, 1900)]
        self.assertEqual(job.evaluate(account(), book, CONFIG), [])

    def test_off_basket(self):
        book = [position("US.GME", 10, 500), position("US.AAPL", 10, 3500),
                position("US.COST", 3, 3300)]
        findings = job.evaluate(account(), book, CONFIG)
        self.assertTrue(any("BREACH off-basket: US.GME" in f for f in findings))

    def test_minimum_three_tickers_ignores_zero_share_rows(self):
        book = [position("US.AAPL", 10, 3500), position("US.COST", 0, 0)]
        findings = job.evaluate(account(), book, CONFIG)
        self.assertTrue(any("position concentration" in f for f in findings))

    def test_ballast_required_at_three_names(self):
        book = [position("US.AAPL", 10, 3500), position("US.TSLA", 5, 1900),
                position("US.MSFT", 5, 2000)]
        config = CONFIG | {"basket": CONFIG["basket"] + [{"ticker": "US.MSFT"}]}
        findings = job.evaluate(account(), book, config)
        self.assertTrue(any("diversification floor" in f for f in findings))

    def test_single_asset_cap(self):
        book = [position("US.AAPL", 120, 42000), position("US.COST", 3, 3300),
                position("US.TSLA", 5, 1900)]
        findings = job.evaluate(account(), book, CONFIG)
        self.assertTrue(any("BREACH single-asset cap: US.AAPL" in f for f in findings))

    def test_leverage(self):
        book = [position("US.AAPL", 10, 3500), position("US.COST", 3, 3300),
                position("US.TSLA", 5, 1900)]
        findings = job.evaluate(account(long_market_value=120000), book, CONFIG)
        self.assertTrue(any("BREACH leverage" in f for f in findings))

    def test_unparsed_position_flagged(self):
        broken = position("US.AAPL", 10, 3500)
        broken["market_value"] = None
        findings = job.evaluate(account(), [broken], CONFIG)
        self.assertTrue(any("CHECK unparsed position" in f for f in findings))


class DrawdownTests(unittest.TestCase):
    def test_premarket_compares_to_last_close(self):
        points = [{"date": "2026-11-20", "equity": 100000}, {"date": "2026-11-23", "equity": 102000}]
        dd = job.daily_drawdown(points, "2026-11-24", 99468.0)
        self.assertAlmostEqual(dd, (99468 - 102000) / 102000 * 100)

    def test_postclose_ignores_todays_own_point(self):
        points = [{"date": "2026-11-23", "equity": 100000}, {"date": "2026-11-24", "equity": 97000}]
        dd = job.daily_drawdown(points, "2026-11-24", 97000.0)
        self.assertAlmostEqual(dd, -3.0)

    def test_session_date_rolls_back_early_postclose(self):
        early = datetime(2026, 11, 24, 6, 47, tzinfo=ET)
        self.assertEqual(job.session_date(early, "postclose"), "2026-11-23")
        late = datetime(2026, 11, 24, 16, 5, tzinfo=ET)
        self.assertEqual(job.session_date(late, "postclose"), "2026-11-24")
        self.assertEqual(job.session_date(early, "premarket"), "2026-11-24")
        monday = datetime(2026, 11, 23, 8, 0, tzinfo=ET)
        self.assertEqual(job.session_date(monday, "postclose"), "2026-11-20")


class BuyValidationTests(unittest.TestCase):
    def test_good_order_approves(self):
        reasons, calc = po.validate_order(buy_order(), buy_ctx())
        self.assertEqual(reasons, [])
        self.assertGreaterEqual(calc["score"], 70)
        self.assertGreaterEqual(calc["rr"], 1.8)

    def test_each_gate_fires(self):
        cases = [
            (buy_order(ticker="US.GME"), "outside the fixed basket"),
            (buy_order(researcher_rating="Underweight"), "not Overweight or Hold"),
            (buy_order(qty=0), "positive whole number"),
            (buy_order(stop=350.0), "stop < limit_price < target"),
            (buy_order(target=350.0), "R:R"),
            (buy_order(stop=300.0, target=400.0), "wider than the 1.5 ATR"),
            (buy_order(qty=100), "cap"),
            (buy_order(stop=340.0, target=400.0, qty=200), "cap"),
            (buy_order(limit_price=500.0, stop=490.0, target=600.0), "outside 90%-102%"),
            (buy_order(trend_score=0, flow_score=0), "scorecard"),
        ]
        for order, needle in cases:
            reasons, _ = po.validate_order(order, buy_ctx())
            self.assertTrue(any(needle in r for r in reasons), f"{needle!r} not in {reasons}")

    def test_risk_budget_gate(self):
        ctx = buy_ctx(risk_budget=10.0)
        reasons, _ = po.validate_order(buy_order(), ctx)
        self.assertTrue(any("risk" in r and "budget" in r for r in reasons))

    def test_held_and_open_order_gates(self):
        reasons, _ = po.validate_order(buy_order(), buy_ctx(held={"US.AAPL"}))
        self.assertTrue(any("already held" in r for r in reasons))
        reasons, _ = po.validate_order(buy_order(), buy_ctx(open_tickers={"US.AAPL"}))
        self.assertTrue(any("already has an open order" in r for r in reasons))

    def test_eligibility_gate(self):
        ctx = buy_ctx(snapshots={"US.AAPL": snapshot(price=0.5)})
        reasons, _ = po.validate_order(buy_order(limit_price=0.5, stop=0.4, target=0.7), ctx)
        self.assertTrue(any("eligibility" in r for r in reasons))


class SellValidationTests(unittest.TestCase):
    def sell_ctx(self, **over):
        return buy_ctx(
            held={"US.AAPL"}, held_qty={"US.AAPL": 57},
            held_value={"US.AAPL": 19750.5}, **over,
        )

    def test_good_sell_approves(self):
        order = {"ticker": "US.AAPL", "side": "SELL", "qty": 57, "limit_price": 345.0}
        reasons, calc = po.validate_sell(order, self.sell_ctx())
        self.assertEqual(reasons, [])
        self.assertAlmostEqual(calc["cost"], 57 * 345.0)

    def test_sell_gates(self):
        base = {"ticker": "US.AAPL", "side": "SELL", "qty": 57, "limit_price": 345.0}
        cases = [
            (base | {"qty": 58}, "exceeds the held"),
            (base | {"qty": -1}, "positive whole number"),
            (base | {"limit_price": 500.0}, "outside 98%-110%"),
            (base | {"ticker": "US.TSLA"}, "not held"),
        ]
        for order, needle in cases:
            reasons, _ = po.validate_sell(order, self.sell_ctx())
            self.assertTrue(any(needle in r for r in reasons), f"{needle!r} not in {reasons}")
        reasons, _ = po.validate_sell(base, self.sell_ctx(open_tickers={"US.AAPL"}))
        self.assertTrue(any("already has an open order" in r for r in reasons))
        ctx = self.sell_ctx(snapshots={"US.AAPL": snapshot() | {"suspension": True}})
        reasons, _ = po.validate_sell(base, ctx)
        self.assertTrue(any("suspended" in r for r in reasons))

    def test_confirmation_code_covers_side(self):
        buy = {"orders": [buy_order()]}
        sell = {"orders": [buy_order() | {"side": "SELL"}]}
        self.assertNotEqual(po.confirmation_code(buy), po.confirmation_code(sell))

    def test_sell_log_entry(self):
        order = {"ticker": "US.AAPL", "side": "SELL", "qty": 57, "limit_price": 345.0}
        calc = {"entry": 345.0, "cost": 19665.0}
        entry = po.order_log_entry(order, calc, "approved", "ok", datetime(2026, 11, 24, 10, 0, tzinfo=ET))
        self.assertEqual(entry["action_taken"], "SELL 57 @ 345.00 limit (submitted)")
        self.assertIsNone(entry["scorecard_score"])
        self.assertIsNone(entry["risk_reward"])
        self.assertIsNone(entry["stop"])


class PortfolioTests(unittest.TestCase):
    def orders(self):
        return [
            {"ticker": "US.AAPL", "qty": 57, "limit_price": 346.5},
            {"ticker": "US.COST", "qty": 18, "limit_price": 1058.0},
            {"ticker": "US.TSLA", "qty": 21, "limit_price": 376.5},
        ]

    def test_approved_book_passes(self):
        self.assertEqual(po.portfolio_reasons(self.orders(), buy_ctx()), [])

    def test_book_gates(self):
        ctx = buy_ctx()
        self.assertTrue(any(">= 3" in r for r in po.portfolio_reasons(self.orders()[:1], ctx)))
        no_ballast = [o for o in self.orders() if o["ticker"] != "US.COST"] + [
            {"ticker": "US.JPM", "qty": 10, "limit_price": 300.0}]
        reasons = po.portfolio_reasons(no_ballast, buy_ctx(config=CONFIG | {"ballast": ["US.COST"]}))
        self.assertTrue(any("no ballast" in r for r in reasons))
        big = self.orders()[:2] + [{"ticker": "US.TSLA", "qty": 200, "limit_price": 376.5}]
        reasons = po.portfolio_reasons(big, buy_ctx())
        self.assertTrue(any("of net assets" in r for r in reasons))
        self.assertTrue(any("cash after fills" in r for r in reasons))


def bars_from_closes(closes):
    return [
        {"time_key": f"2026-09-{i + 1:02d}", "high_price": c + 5, "low_price": c - 5, "close_price": c}
        for i, c in enumerate(closes)
    ]


class ExitMonitorTests(unittest.TestCase):
    ENTRY, ATR, STOP, TARGET = 100.0, 10.0, 90.0, 200.0
    TODAY = datetime(2026, 11, 24).date()
    SESSIONS = ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27")

    def run_case(self, last, qty=10, saved=None, closes=None, ticket=None):
        position = {"ticker": "US.AAPL", "shares": qty, "avg_entry": self.ENTRY,
                    "current_price": last, "unrealized_pnl": 0.0}
        state = {"US.AAPL": saved} if saved else {}
        levels = {"US.AAPL": ticket or {"stop": self.STOP, "target": self.TARGET}}
        bars = bars_from_closes(closes or [self.ENTRY] * 60)
        return em.evaluate_position(position, levels, state, bars, last, self.TODAY, session_dates=self.SESSIONS)

    def saved(self, **over):
        base = {"atr": self.ATR, "stop": self.STOP, "target": self.TARGET,
                "fill_date": self.TODAY.isoformat(), "highest": self.ENTRY}
        return base | over

    def test_stop_hit_sells_all(self):
        _, sells = self.run_case(89.0, saved=self.saved())
        self.assertEqual(len(sells), 1)
        self.assertEqual(sells[0]["qty"], 10)
        self.assertEqual(sells[0]["side"], "SELL")
        self.assertIn("STOP", sells[0]["thesis_summary"])

    def test_target_hit_sells_all(self):
        _, sells = self.run_case(201.0, saved=self.saved(highest=201.0))
        self.assertEqual(sells[0]["qty"], 10)
        self.assertIn("TARGET", sells[0]["thesis_summary"])

    def test_time_stop_after_two_days_without_progress(self):
        _, sells = self.run_case(99.0, saved=self.saved(fill_date="2026-11-20"))
        self.assertIn("TIME-STOP", sells[0]["thesis_summary"])

    def test_ema10_break_after_one_day(self):
        closes = [110.0] * 60  # EMA10 = 110, well above the 99.0 last price
        _, sells = self.run_case(99.0, saved=self.saved(fill_date="2026-11-23"), closes=closes)
        self.assertIn("10 EMA", sells[0]["thesis_summary"])

    def test_current_session_counts_for_ema_before_time_stop_cutoff(self):
        position = {"ticker": "US.AAPL", "shares": 10, "avg_entry": self.ENTRY}
        state = {"US.AAPL": self.saved(fill_date="2026-11-24")}
        _, sells = em.evaluate_position(
            position, {"US.AAPL": {"stop": self.STOP, "target": self.TARGET}}, state,
            bars_from_closes([110.0] * 60), 99.0, datetime(2026, 11, 25).date(),
            session_dates=self.SESSIONS, completed_through=datetime(2026, 11, 24).date(),
        )
        self.assertIn("10 EMA", sells[0]["thesis_summary"])
        self.assertNotIn("TIME-STOP", sells[0]["thesis_summary"])

    def test_flat_position_holds(self):
        actions, sells = self.run_case(105.0, saved=self.saved())
        self.assertEqual(sells, [])
        self.assertIn("hold", actions[0])

    def test_breakeven_move_at_one_and_half_atr(self):
        _, sells = self.run_case(116.0, saved=self.saved(highest=116.0))
        self.assertEqual(sells, [])
        # state is mutated through the dict passed in; re-run to inspect
        position = {"ticker": "US.AAPL", "shares": 10, "avg_entry": self.ENTRY}
        state = {"US.AAPL": self.saved(highest=116.0)}
        em.evaluate_position(position, {"US.AAPL": {"stop": self.STOP, "target": self.TARGET}},
                             state, bars_from_closes([self.ENTRY] * 60), 116.0, self.TODAY,
                             session_dates=self.SESSIONS)
        self.assertEqual(state["US.AAPL"]["stop"], self.ENTRY)
        self.assertFalse(state["US.AAPL"]["scaled_out"])

    def test_scale_out_at_two_atr_and_trail(self):
        position = {"ticker": "US.AAPL", "shares": 10, "avg_entry": self.ENTRY}
        state = {"US.AAPL": self.saved(highest=121.0)}
        _, sells = em.evaluate_position(position, {"US.AAPL": {"stop": self.STOP, "target": self.TARGET}},
                                        state, bars_from_closes([self.ENTRY] * 60), 121.0, self.TODAY,
                                        session_dates=self.SESSIONS)
        self.assertEqual(sells[0]["qty"], 5)
        self.assertIn("SCALE-OUT", sells[0]["thesis_summary"])
        saved = state["US.AAPL"]
        self.assertFalse(saved["scaled_out"])
        self.assertEqual(saved["scale_qty"], 5)
        self.assertAlmostEqual(saved["stop"], 121.0 - 1.5 * self.ATR)

    def test_trailing_stop_rises_after_scale_out(self):
        position = {"ticker": "US.AAPL", "shares": 5, "avg_entry": self.ENTRY}
        state = {"US.AAPL": self.saved(scaled_out=True, highest=130.0, stop=100.0)}
        actions, sells = em.evaluate_position(position, {"US.AAPL": {"stop": self.STOP, "target": self.TARGET}},
                                              state, bars_from_closes([self.ENTRY] * 60), 125.0, self.TODAY,
                                              session_dates=self.SESSIONS)
        self.assertEqual(sells, [])
        self.assertAlmostEqual(state["US.AAPL"]["stop"], 115.0)

    def test_missing_stop_is_flagged_not_traded(self):
        actions, sells = self.run_case(105.0, ticket={"stop": None, "target": None})
        self.assertEqual(sells, [])
        self.assertIn("no stop on record", actions[0])

    def test_trading_days_since_skips_weekends(self):
        self.assertEqual(em.trading_days_since("2026-11-20", self.TODAY, self.SESSIONS), 2)  # Fri -> Tue
        self.assertEqual(em.trading_days_since("2026-11-24", self.TODAY, self.SESSIONS), 0)

    def test_completed_session_cutoff_excludes_in_progress_session(self):
        self.assertEqual(
            em.completed_session_cutoff(datetime(2026, 11, 24, 15, 59), self.SESSIONS).isoformat(),
            "2026-11-23",
        )
        self.assertEqual(
            em.completed_session_cutoff(datetime(2026, 11, 24, 16, 0), self.SESSIONS).isoformat(),
            "2026-11-24",
        )

    def test_completed_session_cutoff_skips_thanksgiving(self):
        self.assertEqual(
            em.completed_session_cutoff(datetime(2026, 11, 26, 12, 0), self.SESSIONS).isoformat(),
            "2026-11-25",
        )


if __name__ == "__main__":
    unittest.main()
