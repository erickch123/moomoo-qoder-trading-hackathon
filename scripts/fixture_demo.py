#!/usr/bin/env python3
"""Credential-free demonstration using only bundled fixtures and production rules.

Run from the project root:
  python3 scripts/fixture_demo.py

This command performs no CLI, network, account, or broker calls and writes no
files. In particular, it never refreshes or overwrites live dashboard data.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))

import place_orders as po  # noqa: E402
import validation  # noqa: E402


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text())


def build_context(config, raw):
    return {
        "config": config,
        "basket": {entry["ticker"] for entry in config["basket"]},
        "snapshots": raw["snapshots"],
        "atr": raw["atr"],
        "held": set(raw["held"]),
        "held_qty": raw["held_qty"],
        "held_value": raw["held_value"],
        "open_tickers": set(raw["open_tickers"]),
        "equity": raw["equity"],
        "cash": raw["cash"],
        "risk_budget": raw["risk_budget"],
    }


def print_results(label, ticket, results):
    print(f"\n{label}")
    for order, (reasons, calc) in zip(ticket["orders"], results):
        verdict = "VETO" if reasons else "APPROVE"
        details = ""
        if calc:
            details = f" | limit={calc['entry']:.2f} cost={calc['cost']:.2f}"
            if calc.get("score") is not None:
                details += f" score={calc['score']:.1f} R:R={calc['rr']:.2f}"
        print(f"  {po.side_of(order)} {order['ticker']} qty={order['qty']}: {verdict}{details}")
        for reason in reasons:
            print(f"    - {reason}")


def main():
    print("FIXTURE ONLY — offline validation and trading-rule demonstration")
    print("No credentials, CLI, network, account, broker, or dashboard writes are used.")

    try:
        config = load_fixture("config.json")
        contexts = load_fixture("rule_context.json")
        tickets = [
            ("BUY fixture", load_fixture("valid_buy_ticket.json"), "buy"),
            ("SELL fixture", load_fixture("valid_sell_ticket.json"), "sell"),
        ]
        validation.validate_config(config)
        for _, ticket, _ in tickets:
            validation.validate_ticket(ticket)
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(f"FIXTURE ONLY input error: {error}", file=sys.stderr)
        print("orders_submitted=0")
        return 1
    except validation.ValidationError as error:
        print(f"FIXTURE ONLY {error}", file=sys.stderr)
        print("orders_submitted=0")
        return 1

    failed = False
    for label, ticket, context_name in tickets:
        ctx = build_context(config, contexts[context_name])
        results = po.evaluate_ticket(ticket, ctx)
        print_results(label, ticket, results)
        failed = failed or any(reasons for reasons, _ in results)

    print(f"\nFixture verdict: {'FAIL' if failed else 'PASS'}")
    print("orders_submitted=0")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
