#!/usr/bin/env python3
"""Deterministic stress replay through production entry, portfolio, and exit rules."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import exit_monitor as em
import place_orders as po
import trading_job as job


SESSIONS = ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27")
CONFIG = {
    "starting_equity": 100000,
    "basket": [{"ticker": ticker} for ticker in ("US.AAPL", "US.MSFT", "US.META", "US.COST")],
    "ballast": ["US.COST"],
}


def bars(price=100.0):
    return [
        {"time_key": f"2026-09-{index + 1:02d}", "high_price": price + 2,
         "low_price": price - 2, "close_price": price}
        for index in range(60)
    ]


def exit_case(last, qty=10, saved=None):
    position = {"ticker": "US.AAPL", "shares": qty, "avg_entry": 100.0}
    state = {"US.AAPL": {
        "atr": 10.0, "stop": 90.0, "target": 200.0,
        "fill_date": "2026-11-25", "highest": last,
    } | (saved or {})}
    actions, sells = em.evaluate_position(
        position, {}, state, bars(), last, date(2026, 11, 27),
        session_dates=SESSIONS, completed_through=date(2026, 11, 25),
    )
    return actions, sells, state["US.AAPL"]


def entry_context(risk_budget):
    return {
        "config": CONFIG,
        "basket": {"US.AAPL"},
        "snapshots": {"US.AAPL": {
            "last_price": 100.0, "total_market_val": 3e12, "suspension": False,
        }},
        "atr": {"US.AAPL": 5.0},
        "held": set(), "held_qty": {}, "held_value": {}, "open_tickers": set(),
        "equity": 40000.0, "cash": 40000.0, "risk_budget": risk_budget,
    }


def entry_order():
    return {
        "ticker": "US.AAPL", "qty": 70, "limit_price": 100.0,
        "stop": 95.0, "target": 110.0, "researcher_rating": "Overweight",
        "trend_score": 30, "flow_score": 20,
    }


class ScenarioReplayTests(unittest.TestCase):
    def test_gap_through_stop_liquidates_full_held_quantity(self):
        _, sells, _ = exit_case(80.0)
        self.assertEqual([sell["qty"] for sell in sells], [10])
        self.assertIn("STOP", sells[0]["thesis_summary"])
        self.assertEqual(sells[0]["limit_price"], round(80.0 * em.MARKETABLE_DISCOUNT, 2))

    def test_target_gap_liquidates_instead_of_scaling_out(self):
        _, sells, _ = exit_case(205.0)
        self.assertEqual([sell["qty"] for sell in sells], [10])
        self.assertIn("TARGET", sells[0]["thesis_summary"])

    def test_partial_scale_fill_proposes_only_the_remainder(self):
        _, sells, saved = exit_case(121.0, qty=6, saved={
            "initial_qty": 10, "scale_qty": 5, "scaled_out": False,
        })
        self.assertFalse(saved["scaled_out"])
        self.assertEqual([sell["qty"] for sell in sells], [1])
        self.assertIn("remaining 1 of 5", sells[0]["thesis_summary"])

    def test_thanksgiving_does_not_count_as_a_completed_session(self):
        _, sells, _ = exit_case(99.0, saved={"fill_date": "2026-11-20"})
        self.assertIn("TIME-STOP: 3 trading days", sells[0]["thesis_summary"])
        self.assertEqual(em.trading_days_since("2026-11-20", "2026-11-25", SESSIONS), 3)
        self.assertEqual(em.trading_days_since("2026-11-20", "2026-11-26", SESSIONS), 3)

    def test_correlated_loss_trips_breaker_and_halved_risk_budget_vetoes(self):
        book = [
            {"ticker": ticker, "shares": 100, "market_value": value}
            for ticker, value in (("US.AAPL", 20000), ("US.MSFT", 20000), ("US.META", 20000))
        ]
        findings = job.evaluate({"net_assets": 97000, "long_market_value": 60000}, book, CONFIG)
        self.assertTrue(any("diversification floor" in finding for finding in findings))
        drawdown = job.daily_drawdown([{"date": "2026-11-25", "equity": 100000}], "2026-11-27", 97000)
        self.assertEqual(drawdown, -3.0)
        self.assertLessEqual(drawdown, job.DAILY_DD_LIMIT_PCT)
        reasons, _ = po.validate_order(entry_order(), entry_context(risk_budget=40000 * 0.0075))
        self.assertTrue(any("per-trade budget" in reason for reason in reasons))
        normal_reasons, _ = po.validate_order(entry_order(), entry_context(risk_budget=40000 * 0.015))
        self.assertEqual(normal_reasons, [])

    def test_unavailable_stale_snapshot_cannot_support_an_entry(self):
        ctx = entry_context(risk_budget=600.0)
        ctx["snapshots"] = {}
        reasons, _ = po.validate_order(entry_order(), ctx)
        self.assertIn("no market snapshot — eligibility unchecked", reasons)


if __name__ == "__main__":
    unittest.main()
