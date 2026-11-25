#!/usr/bin/env python3
"""Prove the fixture demo stays offline and leaves dashboard data untouched."""

import io
import socket
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fixture_demo as demo
import place_orders as po
import trading_job as job


class FixtureDemoTests(unittest.TestCase):
    def test_demo_runs_production_rules_without_io_or_order_submission(self):
        data_dir = ROOT / "dashboard" / "data"
        before = {path: path.read_bytes() for path in data_dir.rglob("*") if path.is_file()}
        stdout = io.StringIO()
        forbidden = AssertionError("fixture demo attempted a forbidden external or write operation")

        with (
            mock.patch.object(subprocess, "run", side_effect=forbidden),
            mock.patch.object(socket, "socket", side_effect=forbidden),
            mock.patch.object(socket, "create_connection", side_effect=forbidden),
            mock.patch.object(po, "verify_competition_account", side_effect=forbidden) as verify,
            mock.patch.object(po, "place", side_effect=forbidden) as place,
            mock.patch.object(po, "log_decision", side_effect=forbidden) as log_decision,
            mock.patch.object(job, "run_json", side_effect=forbidden) as run_json,
            mock.patch.object(job, "write_json", side_effect=forbidden) as write_json,
            redirect_stdout(stdout),
            redirect_stderr(io.StringIO()),
        ):
            result = demo.main()

        self.assertEqual(result, 0)
        output = stdout.getvalue()
        self.assertIn("FIXTURE ONLY", output)
        self.assertIn("BUY fixture", output)
        self.assertIn("SELL fixture", output)
        self.assertIn("Fixture verdict: PASS", output)
        self.assertIn("orders_submitted=0", output)
        verify.assert_not_called()
        place.assert_not_called()
        log_decision.assert_not_called()
        run_json.assert_not_called()
        write_json.assert_not_called()

        after = {path: path.read_bytes() for path in data_dir.rglob("*") if path.is_file()}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
