#!/usr/bin/env python3

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import reconcile_outcomes as outcomes

ET = ZoneInfo("America/New_York")
OBSERVED = "2026-11-26T04:30:00-05:00"


def decision(**over):
    base = {
        "timestamp": "2026-11-24T06:45:52-05:00",
        "ticker": "US.AAPL",
        "auditor_verdict": {"status": "approved"},
        "action_taken": "BUY 57 @ 346.50 limit (submitted)",
    }
    return base | over


def order(**over):
    created = int(datetime(2026, 11, 24, 6, 45, 56, tzinfo=ET).timestamp() * 1_000_000)
    updated = int(datetime(2026, 11, 24, 9, 11, 6, tzinfo=ET).timestamp() * 1_000_000)
    base = {
        "order_id": "3303855", "symbol": "AAPL", "side": 1,
        "qty": "57", "price": "346.5", "status": 4,
        "cum_qty": "57", "avg_fill_price": "346.5",
        "create_time": str(created), "update_time": str(updated),
    }
    return base | over


class ReconciliationTests(unittest.TestCase):
    def test_links_fill_without_changing_decision(self):
        original = decision()
        before = json.dumps(original, sort_keys=True)
        events, unmatched = outcomes.reconcile([original], [order()], OBSERVED)
        self.assertEqual(unmatched, [])
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["broker_order_id"], "3303855")
        self.assertEqual(event["order_status"], "Filled")
        self.assertEqual(event["filled_qty"], 57)
        self.assertEqual(event["avg_fill_price"], 346.5)
        self.assertEqual(event["decision_timestamp"], original["timestamp"])
        self.assertEqual(json.dumps(original, sort_keys=True), before)

    def test_rejects_mismatch_and_ambiguity(self):
        mismatch = order(symbol="TSLA")
        events, unmatched = outcomes.reconcile([decision()], [mismatch], OBSERVED)
        self.assertEqual(events, [])
        self.assertEqual(len(unmatched), 1)
        events, unmatched = outcomes.reconcile(
            [decision()], [order(), order(order_id="other")], OBSERVED
        )
        self.assertEqual(events, [])
        self.assertEqual(len(unmatched), 1)

    def test_explicit_order_id_is_preferred(self):
        entry = decision(broker_order_id="3303855")
        duplicate = order(order_id="different", create_time="0")
        events, unmatched = outcomes.reconcile([entry], [duplicate, order()], OBSERVED)
        self.assertEqual(unmatched, [])
        self.assertEqual(events[0]["broker_order_id"], "3303855")

    def test_partial_fill_and_terminal_update_have_distinct_keys(self):
        partial = order(status=6, cum_qty="20", avg_fill_price="346.5")
        filled = order(status=4, cum_qty="57", avg_fill_price="346.4", update_time="1795540000000000")
        first, _ = outcomes.reconcile([decision()], [partial], OBSERVED)
        second, _ = outcomes.reconcile([decision()], [filled], OBSERVED)
        self.assertNotEqual(first[0]["evidence_key"], second[0]["evidence_key"])
        self.assertEqual(first[0]["order_status"], "Partially filled")
        self.assertEqual(second[0]["filled_qty"], 57)

    def test_append_is_idempotent_and_append_only(self):
        events, _ = outcomes.reconcile([decision()], [order()], OBSERVED)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outcomes.jsonl"
            self.assertEqual(outcomes.append_new_events(path, events), 1)
            first = path.read_text()
            self.assertEqual(outcomes.append_new_events(path, events), 0)
            self.assertEqual(path.read_text(), first)
            changed = [events[0] | {"evidence_key": "new-state", "filled_qty": 56}]
            self.assertEqual(outcomes.append_new_events(path, changed), 1)
            self.assertTrue(path.read_text().startswith(first))

    def test_vetoes_and_dry_run_wording_do_not_match(self):
        rows = [
            decision(auditor_verdict={"status": "vetoed"}),
            decision(action_taken="BUY 57 @ 346.50 limit — BROKER ERROR"),
        ]
        events, unmatched = outcomes.reconcile(rows, [order()], OBSERVED)
        self.assertEqual(events, [])
        self.assertEqual(unmatched, [])


if __name__ == "__main__":
    unittest.main()
