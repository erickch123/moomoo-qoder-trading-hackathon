#!/usr/bin/env python3
"""Offline fill-aware exit-state tests (EXE-001).

No moomoo CLI, no network, no account or broker access: every case feeds
fixtures straight into exit_monitor.evaluate_position / write_exit_ticket.

  python3 -m unittest tests.test_exit_fills -v
"""

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import exit_monitor as em

TODAY = date(2026, 11, 25)
SESSIONS = ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27")


def bars_from_closes(closes):
    return [
        {"time_key": f"2026-09-{i + 1:02d}", "high_price": c + 5, "low_price": c - 5, "close_price": c}
        for i, c in enumerate(closes)
    ]


class ExitFillCase(unittest.TestCase):
    ENTRY, ATR, STOP, TARGET = 100.0, 10.0, 90.0, 200.0
    TICKER = "US.AAPL"

    def saved(self, **over):
        base = {
            "entry": self.ENTRY, "atr": self.ATR, "stop": self.STOP, "target": self.TARGET,
            "fill_date": "2026-11-24", "highest": self.ENTRY, "scaled_out": False,
        }
        return base | over

    def evaluate(self, qty, last, saved, open_sells=None, state=None, ticker=None):
        ticker = ticker or self.TICKER
        state = state if state is not None else {ticker: saved}
        current = state[ticker]
        position = {"ticker": ticker, "shares": qty, "avg_entry": current["entry"],
                    "current_price": last, "unrealized_pnl": 0.0}
        levels = {ticker: {"stop": current["stop"], "target": current["target"]}}
        bars = bars_from_closes([last] * 60)  # EMA10 == last, so no EMA exit interferes
        actions, sells = em.evaluate_position(
            position, levels, state, bars, last, TODAY, open_sells=open_sells,
            session_dates=SESSIONS,
        )
        return actions, sells, state.get(ticker, {})


class ScaleOutProposalTests(ExitFillCase):
    def test_proposal_is_not_a_fill(self):
        saved = self.saved(initial_qty=10, highest=121.0)
        actions, sells, state = self.evaluate(10, 121.0, saved)
        self.assertEqual(sells[0]["qty"], 5)
        self.assertIn("SCALE-OUT", sells[0]["thesis_summary"])
        self.assertFalse(state["scaled_out"], "a proposed SELL must not set scaled_out")
        self.assertEqual(state["initial_qty"], 10)
        self.assertEqual(state["scale_qty"], 5)

    def test_repeated_runs_are_idempotent_without_fills(self):
        saved = self.saved(initial_qty=10, highest=121.0)
        _, sells1, state1 = self.evaluate(10, 121.0, saved)
        # Second run: same broker state, state carried over, no open order.
        _, sells2, state2 = self.evaluate(10, 121.0, None, state={"US.AAPL": state1})
        self.assertEqual(sells1, sells2)
        self.assertEqual(state1, state2)
        self.assertFalse(state2["scaled_out"])

    def test_submitted_unfilled_sell_blocks_duplicate(self):
        saved = self.saved(initial_qty=10, highest=121.0)
        actions, sells, state = self.evaluate(10, 121.0, saved, open_sells={"US.AAPL": 5})
        self.assertEqual(sells, [], "an open SELL must suppress a duplicate scale-out ticket")
        self.assertFalse(state["scaled_out"])
        self.assertTrue(any("no duplicate" in a for a in actions))


class PartialFillTests(ExitFillCase):
    def test_partial_fill_with_open_remainder_keeps_state(self):
        # 3 of the 5 scale-out shares filled, 2 still working on an open order.
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        actions, sells, state = self.evaluate(7, 121.0, saved, open_sells={"US.AAPL": 2})
        self.assertEqual(sells, [])
        self.assertFalse(state["scaled_out"], "partial fills are not a full scale-out")
        self.assertEqual(state["initial_qty"], 10)
        self.assertEqual(state["scale_qty"], 5)

    def test_partial_fill_then_cancel_proposes_only_remainder(self):
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        _, sells, state = self.evaluate(7, 121.0, saved, open_sells={})
        self.assertEqual(len(sells), 1)
        self.assertEqual(sells[0]["qty"], 2, "only the unfilled 2 of 5 may be re-proposed")
        self.assertIn("remaining 2 of 5", sells[0]["thesis_summary"])
        self.assertFalse(state["scaled_out"])

    def test_full_scale_out_recognised_from_held_quantity(self):
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        _, sells, state = self.evaluate(5, 121.0, saved)
        self.assertTrue(state["scaled_out"])
        self.assertEqual(sells, [], "no further scale-out once the full quantity filled")

    def test_full_exit_uses_actual_held_qty_after_partial_fill(self):
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        _, sells, _ = self.evaluate(7, 89.0, saved)  # stop hit
        self.assertEqual(sells[0]["qty"], 7)
        self.assertIn("STOP", sells[0]["thesis_summary"])


class ReconciliationTests(ExitFillCase):
    def test_cost_mismatch_normalizes_on_next_run(self):
        # Mirror of the live COST mismatch: 18 held, initial_qty 18,
        # scaled_out true from an unsubmitted proposal. Must reset safely.
        saved = {
            "entry": 954.0800000000002, "atr": 20.242414285714272,
            "stop": 1061.35, "target": 1093.0, "fill_date": "2026-11-24",
            "highest": 1091.71, "scaled_out": True, "initial_qty": 18,
        }
        actions, sells, state = self.evaluate(18, 1088.0, saved, ticker="US.COST")
        self.assertFalse(state["scaled_out"], "held == initial_qty means nothing was sold")
        self.assertTrue(any("reconcile scaled_out -> False" in a for a in actions))
        # Price is still above entry + 2 ATR, so the scale-out is re-proposed once.
        self.assertEqual(len(sells), 1)
        self.assertEqual(sells[0]["qty"], 9)
        self.assertIn("SCALE-OUT", sells[0]["thesis_summary"])

    def test_cost_mismatch_still_normalizes_when_target_fires(self):
        saved = {
            "entry": 954.08, "atr": 20.24, "stop": 1061.35, "target": 1093.0,
            "fill_date": "2026-11-24", "highest": 1091.71, "scaled_out": True,
            "initial_qty": 18,
        }
        _, sells, state = self.evaluate(18, 1093.48, saved, ticker="US.COST")
        self.assertFalse(state["scaled_out"])
        self.assertEqual(sells[0]["qty"], 18)
        self.assertIn("TARGET", sells[0]["thesis_summary"])

    def test_legacy_scaled_out_without_initial_qty_is_preserved(self):
        # Pre-EXE-001 state trusted a real scale-out; keep trailing, no new SELL.
        saved = self.saved(scaled_out=True, highest=130.0, stop=100.0)
        saved.pop("initial_qty", None)
        _, sells, state = self.evaluate(5, 125.0, saved)
        self.assertTrue(state["scaled_out"])
        self.assertEqual(state["initial_qty"], 10)
        self.assertEqual(sells, [])
        self.assertAlmostEqual(state["stop"], 115.0)  # trailing stop still rises

    def test_missed_fills_upgrade_scaled_out_from_quantity_evidence(self):
        # State says not scaled out, but the broker shows the shares are gone.
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        actions, _, state = self.evaluate(5, 121.0, saved)
        self.assertTrue(state["scaled_out"])
        self.assertTrue(any("reconcile scaled_out -> True" in a for a in actions))


class ExitPriorityTests(ExitFillCase):
    def test_target_takes_priority_over_scale_out(self):
        saved = self.saved(initial_qty=10, highest=201.0)
        _, sells, state = self.evaluate(10, 201.0, saved)
        self.assertEqual(sells[0]["qty"], 10, "target exits the whole position")
        self.assertIn("TARGET", sells[0]["thesis_summary"])
        self.assertFalse(state["scaled_out"])

    def test_stop_with_open_sell_proposes_no_duplicate(self):
        saved = self.saved(initial_qty=10, scale_qty=5, highest=121.0)
        actions, sells, _ = self.evaluate(7, 89.0, saved, open_sells={"US.AAPL": 2})
        self.assertEqual(sells, [])
        self.assertTrue(any("STOP" in a and "open SELL" in a for a in actions))

    def test_stop_without_open_sell_still_sells_everything(self):
        saved = self.saved(initial_qty=10, highest=121.0)
        _, sells, _ = self.evaluate(10, 89.0, saved, open_sells={})
        self.assertEqual(sells[0]["qty"], 10)


class TicketIdempotencyTests(ExitFillCase):
    def test_daily_ticket_overwrites_identically(self):
        sells = [{"ticker": "US.COST", "side": "SELL", "qty": 9,
                  "limit_price": 1083.48, "thesis_summary": "SCALE-OUT 50%", "regime": "Trend"}]
        with tempfile.TemporaryDirectory() as tmp:
            original = em.TICKETS
            em.TICKETS = Path(tmp)
            try:
                path1 = em.write_exit_ticket(sells, TODAY)
                first = path1.read_text()
                path2 = em.write_exit_ticket(sells, TODAY)
                self.assertEqual(path1, path2)
                self.assertEqual(first, path2.read_text())
                self.assertEqual(len(list(Path(tmp).glob("*.json"))), 1)
                ticket = json.loads(first)
                self.assertEqual(ticket["date"], TODAY.isoformat())
                self.assertEqual(ticket["generated_by"], "exit_monitor")
                self.assertEqual(ticket["orders"], sells)
            finally:
                em.TICKETS = original


if __name__ == "__main__":
    unittest.main()
