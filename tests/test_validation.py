#!/usr/bin/env python3
"""Offline ticket/config boundary tests; no CLI, network, or account access."""

import copy
import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))

import fixture_demo as demo
import place_orders as po
import validation


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text())


class TicketValidationTests(unittest.TestCase):
    def assertInvalid(self, ticket, needle):
        with self.assertRaises(validation.ValidationError) as raised:
            validation.validate_ticket(ticket)
        self.assertIn(needle, str(raised.exception))

    def test_valid_buy_and_sell_fixtures_pass_structure_and_business_rules(self):
        config = load_fixture("config.json")
        contexts = load_fixture("rule_context.json")
        validation.validate_config(config)
        for ticket_name, context_name in (
            ("valid_buy_ticket.json", "buy"),
            ("valid_sell_ticket.json", "sell"),
        ):
            with self.subTest(ticket=ticket_name):
                ticket = load_fixture(ticket_name)
                validation.validate_ticket(ticket)
                ctx = demo.build_context(config, contexts[context_name])
                results = po.evaluate_ticket(ticket, ctx)
                self.assertTrue(results)
                self.assertEqual([reasons for reasons, _ in results], [[]] * len(results))

    def test_top_level_and_action_arrays_must_have_json_types(self):
        for value in (None, [], "ticket", 1):
            with self.subTest(value=value):
                self.assertInvalid(value, "top level must be a JSON object")
        self.assertInvalid({}, "orders must be an array")
        self.assertInvalid({"orders": {}, "skips": []}, "orders must be an array")
        self.assertInvalid({"orders": [], "skips": {}}, "skips must be an array")
        self.assertInvalid({"orders": ["BUY"], "skips": []}, "orders[0] must be an object")
        self.assertInvalid({"orders": [], "skips": ["NVDA"]}, "skips[0] must be an object")

    def test_common_order_fields_are_required_and_checked(self):
        base = load_fixture("valid_buy_ticket.json")
        for field in ("ticker", "qty", "limit_price"):
            ticket = copy.deepcopy(base)
            del ticket["orders"][0][field]
            with self.subTest(missing=field):
                self.assertInvalid(ticket, f"orders[0].{field} is required")

        for qty in (0, -1, 1.5, 1.0, "1", True, None):
            ticket = copy.deepcopy(base)
            ticket["orders"][0]["qty"] = qty
            with self.subTest(qty=qty):
                self.assertInvalid(ticket, "orders[0].qty must be a positive integer")

        for limit in (0, -1, "346.5", True, None, math.nan, math.inf):
            ticket = copy.deepcopy(base)
            ticket["orders"][0]["limit_price"] = limit
            with self.subTest(limit=limit):
                self.assertInvalid(ticket, "orders[0].limit_price must be a finite positive number")

    def test_side_and_side_specific_required_fields(self):
        base = load_fixture("valid_buy_ticket.json")
        for side in ("HOLD", "", 1, None, True):
            ticket = copy.deepcopy(base)
            ticket["orders"][0]["side"] = side
            with self.subTest(side=side):
                self.assertInvalid(ticket, "side must be BUY or SELL")

        ticket = copy.deepcopy(base)
        ticket["orders"][0]["side"] = "buy"
        validation.validate_ticket(ticket)  # Existing case-insensitive side behavior is preserved.

        for field in ("stop", "target", "researcher_rating", "trend_score", "flow_score", "thesis_summary"):
            ticket = copy.deepcopy(base)
            del ticket["orders"][0][field]
            with self.subTest(buy_missing=field):
                self.assertInvalid(ticket, f"orders[0].{field} is required")

        sell = load_fixture("valid_sell_ticket.json")
        del sell["orders"][0]["thesis_summary"]
        self.assertInvalid(sell, "orders[0].thesis_summary is required")
        sell = load_fixture("valid_sell_ticket.json")
        sell["orders"][0]["thesis_summary"] = "  "
        self.assertInvalid(sell, "thesis_summary must be a non-empty string")

    def test_tickers_are_full_valid_strings_and_unique_per_ticket(self):
        base = load_fixture("valid_buy_ticket.json")
        for ticker in (None, "", "AAPL", "us.aapl", "US.", " US.AAPL", 7):
            ticket = copy.deepcopy(base)
            ticket["orders"][0]["ticker"] = ticker
            with self.subTest(ticker=ticker):
                self.assertInvalid(ticket, "full market-prefixed ticker")

        duplicate = copy.deepcopy(base)
        duplicate["orders"][1] = copy.deepcopy(duplicate["orders"][0])
        self.assertInvalid(duplicate, "duplicates another order")

        duplicate_skip = {
            "orders": [],
            "skips": [
                {"ticker": "US.AAPL", "reason": "first"},
                {"ticker": "US.AAPL", "reason": "second"},
            ],
        }
        self.assertInvalid(duplicate_skip, "duplicates another skip")

        conflicting = load_fixture("valid_buy_ticket.json")
        conflicting["skips"] = [{"ticker": "US.AAPL", "reason": "conflict"}]
        self.assertInvalid(conflicting, "also appears in orders")

    def test_skips_require_actionable_ticker_and_reason(self):
        self.assertInvalid({"orders": [], "skips": [{}]}, "skips[0].ticker is required")
        self.assertInvalid(
            {"orders": [], "skips": [{"ticker": "US.AAPL"}]},
            "skips[0].reason must be a non-empty string",
        )

    def test_validation_errors_do_not_echo_input_values(self):
        ticket = load_fixture("valid_buy_ticket.json")
        ticket["orders"][0]["qty"] = "DO-NOT-ECHO-THIS-VALUE"
        with self.assertRaises(validation.ValidationError) as raised:
            validation.validate_ticket(ticket)
        self.assertIn("orders[0].qty", str(raised.exception))
        self.assertNotIn("DO-NOT-ECHO-THIS-VALUE", str(raised.exception))


class ConfigValidationTests(unittest.TestCase):
    def assertInvalid(self, config, needle):
        with self.assertRaises(validation.ValidationError) as raised:
            validation.validate_config(config)
        self.assertIn(needle, str(raised.exception))

    def test_valid_fixture_config_passes(self):
        validation.validate_config(load_fixture("config.json"))

    def test_config_top_level_starting_equity_and_basket(self):
        for value in (None, [], "config"):
            with self.subTest(value=value):
                self.assertInvalid(value, "top level must be a JSON object")

        for equity in (None, 0, -1, "100000", True, math.nan, math.inf):
            config = load_fixture("config.json")
            config["starting_equity"] = equity
            with self.subTest(equity=equity):
                self.assertInvalid(config, "starting_equity must be a finite positive number")

        for basket in (None, [], {}, "US.AAPL"):
            config = load_fixture("config.json")
            config["basket"] = basket
            with self.subTest(basket=basket):
                self.assertInvalid(config, "basket must be a non-empty array")

        config = load_fixture("config.json")
        config["basket"][1] = config["basket"][0]
        self.assertInvalid(config, "duplicates an earlier basket entry")

        config = load_fixture("config.json")
        config["basket"][0]["ticker"] = "AAPL"
        self.assertInvalid(config, "basket[0].ticker")

    def test_ballast_must_be_a_unique_basket_subset(self):
        config = load_fixture("config.json")
        config["ballast"] = "US.JPM"
        self.assertInvalid(config, "ballast must be an array")

        config = load_fixture("config.json")
        config["ballast"] = ["US.TSLA"]
        self.assertInvalid(config, "must also appear in basket")

        config = load_fixture("config.json")
        config["ballast"] = ["US.JPM", "US.JPM"]
        self.assertInvalid(config, "duplicates an earlier ballast entry")

        config = load_fixture("config.json")
        config["ballast"] = []
        validation.validate_config(config)


class ExecutorBoundaryTests(unittest.TestCase):
    def test_malformed_ticket_aborts_before_account_or_cli_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps({"orders": {}, "skips": []}))
            argv = ["place_orders.py", "--ticket", str(path)]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(po, "verify_competition_account") as verify,
                mock.patch.object(po.job, "run_json") as run_json,
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                po.main()
            self.assertIn("orders must be an array", str(raised.exception))
            verify.assert_not_called()
            run_json.assert_not_called()

    def test_malformed_json_aborts_before_account_or_cli_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json")
            argv = ["place_orders.py", "--ticket", str(path)]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(po, "verify_competition_account") as verify,
                mock.patch.object(po.job, "run_json") as run_json,
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                po.main()
            self.assertIn("not valid JSON", str(raised.exception))
            verify.assert_not_called()
            run_json.assert_not_called()

    def test_malformed_config_aborts_before_account_or_cli_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "config.json").write_text(json.dumps({
                "starting_equity": 100000,
                "basket": [],
                "ballast": [],
            }))
            argv = ["place_orders.py", "--ticket", str(FIXTURES / "valid_buy_ticket.json")]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(po, "DATA", data),
                mock.patch.object(po, "verify_competition_account") as verify,
                mock.patch.object(po.job, "run_json") as run_json,
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                po.main()
            self.assertIn("basket must be a non-empty array", str(raised.exception))
            verify.assert_not_called()
            run_json.assert_not_called()


if __name__ == "__main__":
    unittest.main()
