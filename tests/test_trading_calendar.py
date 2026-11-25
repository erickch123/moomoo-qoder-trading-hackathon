#!/usr/bin/env python3
"""Offline tests for the US trading-session calendar."""

import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import trading_calendar as tc


def payload_row(day, kind="WHOLE", seconds=23400):
    return {"time": day, "trade_date_type": kind, "trade_second": seconds}


class TradingCalendarTests(unittest.TestCase):
    def setUp(self):
        # Thanksgiving (Thursday 2026-11-26) and weekends are intentionally absent.
        # Friday 2026-11-27 is present even though it is a shortened session.
        self.sessions = (
            "2026-11-20", "2026-11-23", "2026-11-24",
            "2026-11-25", "2026-11-27", "2026-11-30",
        )

    def test_thanksgiving_is_not_a_trading_day(self):
        self.assertFalse(tc.is_trading_session("2026-11-26", self.sessions))
        self.assertEqual(tc.trading_days_since("2026-11-25", "2026-11-26", self.sessions), 0)
        self.assertEqual(
            tc.latest_session_on_or_before("2026-11-26", self.sessions),
            date(2026, 11, 25),
        )

    def test_friday_half_day_counts_as_one_session(self):
        self.assertTrue(tc.is_trading_session("2026-11-27", self.sessions))
        self.assertEqual(tc.trading_days_since("2026-11-25", "2026-11-27", self.sessions), 1)
        self.assertEqual(tc.trading_days_since("2026-11-27", "2026-11-30", self.sessions), 1)

    def test_weekends_are_not_counted(self):
        self.assertFalse(tc.is_trading_session("2026-11-21", self.sessions))
        self.assertFalse(tc.is_trading_session("2026-11-22", self.sessions))
        self.assertEqual(tc.trading_days_since("2026-11-20", "2026-11-23", self.sessions), 1)
        self.assertEqual(
            tc.latest_session_on_or_before("2026-11-22", self.sessions),
            date(2026, 11, 20),
        )

    def test_fill_day_is_excluded_and_end_day_is_included(self):
        self.assertEqual(tc.trading_days_since("2026-11-25", "2026-11-25", self.sessions), 0)
        self.assertEqual(tc.trading_days_since("2026-11-24", "2026-11-25", self.sessions), 1)
        with self.assertRaises(ValueError):
            tc.trading_days_since("2026-11-27", "2026-11-25", self.sessions)

    def test_unsorted_duplicate_sessions_have_no_effect(self):
        shuffled = ("2026-11-27", "2026-11-20", "2026-11-25", "2026-11-27",
                    "2026-11-23", "2026-11-24", "2026-11-30", "2026-11-20")
        self.assertEqual(tc.normalise_sessions(shuffled), tuple(
            date.fromisoformat(day) for day in self.sessions
        ))
        self.assertEqual(
            tc.trading_days_since("2026-11-20", "2026-11-30", shuffled),
            tc.trading_days_since("2026-11-20", "2026-11-30", self.sessions),
        )

    def test_missing_session_data_fails_closed(self):
        for missing in (None, [], ()):
            with self.subTest(missing=missing), self.assertRaises(tc.CalendarError):
                tc.trading_days_since("2026-11-25", "2026-11-27", missing)
        with self.assertRaises(tc.CalendarError):
            tc.is_trading_session("2026-11-25", [])

    def test_malformed_session_dates_fail_closed(self):
        for malformed in (["2026/11/25"], ["not-a-date"], [None], "2026-11-25"):
            with self.subTest(malformed=malformed), self.assertRaises(tc.CalendarError):
                tc.normalise_sessions(malformed)

    def test_latest_session_requires_a_prior_session(self):
        with self.assertRaises(tc.CalendarError):
            tc.latest_session_on_or_before("2026-11-19", self.sessions)

    def test_parse_payload_preserves_half_days_and_normalises(self):
        raw = {"trading_days": [
            payload_row("2026-11-27", "MORNING", 12600),
            payload_row("2026-11-25"),
            payload_row("2026-11-27", "MORNING", 12600),
        ]}
        self.assertEqual(tc.parse_session_payload(raw), (
            date(2026, 11, 25), date(2026, 11, 27),
        ))

    def test_malformed_cli_payloads_raise(self):
        bad_payloads = (
            None, {}, {"trading_days": None}, {"trading_days": ["2026-11-25"]},
            {"trading_days": [{"trade_date_type": "WHOLE", "trade_second": 23400}]},
            {"trading_days": [payload_row("2026-11-25", "UNKNOWN")]},
            {"trading_days": [payload_row("2026-11-25", seconds=0)]},
        )
        for raw in bad_payloads:
            with self.subTest(raw=raw), self.assertRaises(tc.CalendarError):
                tc.parse_session_payload(raw)

    def test_fetch_uses_read_only_us_cli_and_validates_range(self):
        raw = {"trading_days": [
            payload_row("2026-11-27", "MORNING", 12600),
            payload_row("2026-11-25"),
        ]}
        with mock.patch.object(tc.job, "run_json", return_value=raw) as run_json:
            sessions = tc.fetch_us_sessions(date(2026, 11, 25), date(2026, 11, 27))
        self.assertEqual(sessions, (date(2026, 11, 25), date(2026, 11, 27)))
        run_json.assert_called_once_with(
            "trading-days", "--market", "US",
            "--start", "2026-11-25", "--end", "2026-11-27",
        )

        outside = {"trading_days": [payload_row("2026-11-24")]}
        with mock.patch.object(tc.job, "run_json", return_value=outside):
            with self.assertRaises(tc.CalendarError):
                tc.fetch_us_sessions("2026-11-25", "2026-11-27")


if __name__ == "__main__":
    unittest.main()
