#!/usr/bin/env python3
"""Open and close long positions on the Moomoo x Qoder competition paper account.

Every order is a limit order, regular session only. A dry run is the default;
nothing reaches the broker unless the confirmation code it prints is passed back.

  python3 scripts/place_orders.py --ticket dashboard/data/tickets/2026-11-24.json
  python3 scripts/place_orders.py --ticket dashboard/data/tickets/2026-11-24.json --execute 1A2B3C4D

Ticket file:
  {"orders": [{ticker, side? ("BUY" default | "SELL"), qty, limit_price,
               stop, target, researcher_rating, regime,
               trend_score (0-35), flow_score (0-25), thesis_summary, stop_basis,
               ex_div_adjust?}],
   "skips":  [{ticker, researcher_rating, regime, reason}]}

SELL orders (e.g. from exit_monitor.py) need only ticker, side, qty,
limit_price and thesis_summary; entry-gate checks (rating, R:R, scorecard,
risk budget, portfolio shape) apply to BUYs only. Sells must target a held
position and cannot exceed the held quantity.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trading_job as job  # noqa: E402
import validation  # noqa: E402

DATA = job.DATA
ACCOUNT = job.ACCOUNT
MARKET = job.MARKET
LOG = DATA / "decision_log.jsonl"

COMPETITION_ACCOUNT_TYPE = 2
SESSION = "RTH"
MIN_SCORE = 70
MIN_RR = 1.8
MAX_RISK_PCT = 0.015
BREAKER_RISK_PCT = 0.0075
MIN_CASH_PCT = 10.0
RATING_CAP = {"Overweight": 0.20, "Hold": 0.08}
RESEARCH_PTS = {"Overweight": 20, "Hold": 10}
LIMIT_BAND = (0.90, 1.02)
SELL_LIMIT_BAND = (0.98, 1.10)


def side_of(order):
    return str(order.get("side", "BUY")).upper()


def verify_competition_account():
    accounts = job.rows(job.run_json("sim", "account", "list"))
    match = [a for a in accounts if str(a.get("account_id")) == ACCOUNT]
    if not match:
        sys.exit(f"ABORT: account {ACCOUNT} is not in the sim account list.")
    if match[0].get("account_type") != COMPETITION_ACCOUNT_TYPE:
        sys.exit(
            f"ABORT: account {ACCOUNT} is account_type {match[0].get('account_type')}, "
            f"expected {COMPETITION_ACCOUNT_TYPE} (competition). No fallback to another paper account."
        )


def atr14(ticker):
    bars = sorted(job.run_json("kline", ticker, "-n", "60")["kline_list"], key=lambda b: b["time_key"])
    true_ranges = [
        max(b["high_price"] - b["low_price"], abs(b["high_price"] - prev["close_price"]), abs(b["low_price"] - prev["close_price"]))
        for prev, b in zip(bars, bars[1:])
    ]
    if len(true_ranges) < 14:
        raise RuntimeError(f"{ticker}: only {len(true_ranges)} daily bars returned — cannot compute ATR14")
    return sum(true_ranges[-14:]) / 14


def validate_sell(order, ctx):
    reasons = []
    ticker = order.get("ticker")
    qty = order.get("qty")
    limit = job.num(order.get("limit_price"))
    if not isinstance(qty, int) or qty <= 0:
        reasons.append("qty must be a positive whole number")
    if limit is None or limit <= 0:
        reasons.append("limit_price must be a positive number")
    if reasons:
        return reasons, {}
    held_qty = int(ctx["held_qty"].get(ticker, 0))
    if held_qty <= 0:
        reasons.append("not held — nothing to sell")
    elif qty > held_qty:
        reasons.append(f"qty {qty} exceeds the held {held_qty}")
    if ticker in ctx["open_tickers"]:
        reasons.append("already has an open order")
    snapshot = ctx["snapshots"].get(ticker)
    if not snapshot:
        reasons.append("no market snapshot — cannot sanity-check the limit")
    else:
        price = job.num(snapshot.get("last_price")) or 0
        if snapshot.get("suspension"):
            reasons.append("suspended — cannot sell")
        elif not SELL_LIMIT_BAND[0] * price <= limit <= SELL_LIMIT_BAND[1] * price:
            reasons.append(
                f"limit {limit:.2f} is outside {SELL_LIMIT_BAND[0]:.0%}-{SELL_LIMIT_BAND[1]:.0%} of the last price "
                f"({price:.2f}) — looks like a typo"
            )
    return reasons, {"entry": limit, "cost": qty * limit}


def validate_order(order, ctx):
    reasons = []
    ticker = order.get("ticker")
    if ticker not in ctx["basket"]:
        reasons.append(f"{ticker} is outside the fixed basket")
    rating = order.get("researcher_rating")
    if rating not in RATING_CAP:
        reasons.append(f"rating {rating!r} is not Overweight or Hold — nothing to buy")

    qty = order.get("qty")
    if not isinstance(qty, int) or qty <= 0:
        reasons.append("qty must be a positive whole number")
    entry, stop, target = (job.num(order.get(k)) for k in ("limit_price", "stop", "target"))
    if None in (entry, stop, target) or not stop < entry < target:
        reasons.append("levels must satisfy stop < limit_price < target")
        return reasons, {}

    snapshot = ctx["snapshots"].get(ticker)
    if not snapshot:
        reasons.append("no market snapshot — eligibility unchecked")
    else:
        price = job.num(snapshot.get("last_price")) or 0
        mcap = job.num(snapshot.get("total_market_val")) or 0
        if snapshot.get("suspension") or price < job.MIN_PRICE or mcap < job.MIN_MCAP:
            reasons.append("fails the eligibility gate (price >= $1, mcap >= $500M, not suspended)")
        reference = price - job.num(order.get("ex_div_adjust"), 0)
        if not LIMIT_BAND[0] * reference <= entry <= LIMIT_BAND[1] * reference:
            reasons.append(
                f"limit {entry:.2f} is outside {LIMIT_BAND[0]:.0%}-{LIMIT_BAND[1]:.0%} of the last price "
                f"({reference:.2f}) — looks like a typo or would fill as a market order"
            )

    if ticker in ctx["held"]:
        reasons.append("already held — this script only opens new positions")
    if ticker in ctx["open_tickers"]:
        reasons.append("already has an open order")

    risk_per_share = entry - stop
    rr = (target - entry) / risk_per_share
    if rr < MIN_RR:
        reasons.append(f"R:R {rr:.2f} is below {MIN_RR}")
    atr = ctx["atr"].get(ticker)
    if atr and risk_per_share > 1.5 * atr:
        reasons.append(f"stop is {risk_per_share / atr:.2f} ATR away — wider than the 1.5 ATR maximum")

    cost = qty * entry
    cap = ctx["equity"] * RATING_CAP.get(rating, 0)
    if cost > cap:
        reasons.append(f"cost ${cost:,.2f} exceeds the {rating} cap of ${cap:,.2f}")
    risk_usd = qty * risk_per_share
    if risk_usd > ctx["risk_budget"]:
        reasons.append(f"risk ${risk_usd:,.2f} exceeds the per-trade budget of ${ctx['risk_budget']:,.2f}")

    score = (
        job.num(order.get("trend_score"), 0)
        + job.num(order.get("flow_score"), 0)
        + RESEARCH_PTS.get(rating, 0)
        + min(20, 20 * rr / 2.5)
    )
    if score < MIN_SCORE:
        reasons.append(f"scorecard {score:.1f} is below {MIN_SCORE}")

    return reasons, {
        "entry": entry, "stop": stop, "target": target, "cost": cost,
        "risk_usd": risk_usd, "rr": rr, "score": score,
    }


def portfolio_reasons(orders, ctx):
    reasons = []
    book = dict(ctx["held_value"])
    for order in orders:
        book[order["ticker"]] = book.get(order["ticker"], 0) + order["qty"] * order["limit_price"]
    new_cost = sum(o["qty"] * o["limit_price"] for o in orders)

    if len(book) < job.MIN_TICKERS:
        reasons.append(f"book would hold {len(book)} ticker(s) — the competition requires >= {job.MIN_TICKERS}")
    ballast = set(ctx["config"].get("ballast", []))
    if len(book) >= job.MIN_TICKERS and ballast and not set(book) & ballast:
        reasons.append(f"book has no ballast name from {', '.join(sorted(ballast))}")
    for ticker, value in book.items():
        if value > ctx["equity"] * job.MAX_SINGLE_ASSET_PCT / 100:
            reasons.append(f"{ticker} would be {value / ctx['equity']:.1%} of net assets (limit {job.MAX_SINGLE_ASSET_PCT:.0f}%)")
    if sum(book.values()) > ctx["equity"]:
        reasons.append("book would exceed net assets — no leverage")
    if ctx["cash"] - new_cost < ctx["equity"] * MIN_CASH_PCT / 100:
        reasons.append(f"cash after fills would be ${ctx['cash'] - new_cost:,.2f}, under the {MIN_CASH_PCT:.0f}% buffer")
    return reasons


def confirmation_code(ticket):
    payload = [
        {k: o.get(k) for k in ("ticker", "side", "qty", "limit_price", "stop", "target")}
        for o in ticket.get("orders", [])
    ]
    digest = hashlib.sha256(
        json.dumps({"account": ACCOUNT, "orders": payload}, sort_keys=True).encode()
    ).hexdigest()
    return digest[:8].upper()


def place(order):
    side = side_of(order).lower()
    cmd = [
        job.cli_path(), "sim", "order", side, order["ticker"], str(order["qty"]),
        "-a", ACCOUNT, "-m", MARKET, "-t", "limit",
        "--price", f"{order['limit_price']:.2f}", "--session", SESSION, "--format", "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(
            f"sim order {side} {order['ticker']} failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:400]}"
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return proc.stdout.strip()[:400]


def log_decision(entry):
    with LOG.open("a") as handle:
        handle.write(json.dumps(entry) + "\n")


def order_log_entry(order, calc, status, reason, now):
    approved = status == "approved"
    side = side_of(order)
    return {
        "timestamp": now.isoformat(timespec="seconds"),
        "ticker": order["ticker"],
        "researcher_rating": order.get("researcher_rating"),
        "thesis_summary": order.get("thesis_summary"),
        "regime": order.get("regime"),
        "scorecard_score": round(calc["score"], 1) if calc.get("score") is not None else None,
        "risk_reward": round(calc["rr"], 2) if calc.get("rr") is not None else None,
        "auditor_verdict": {"status": status, "reason": reason},
        "action_taken": (
            f"{side} {order['qty']} @ {order['limit_price']:.2f} limit (submitted)" if approved else "NO ACTION"
        ),
        "entry": calc["entry"] if approved else None,
        "stop": calc.get("stop") if approved else None,
        "target": calc.get("target") if approved else None,
        "size_usd": round(calc["cost"], 2) if approved else None,
        "outcome": "PENDING" if approved else None,
    }


def print_plan(ticket, results, code, mode, equity):
    print(f"\n{mode} — paper account {ACCOUNT}, limit orders, session {SESSION}")
    print(f"{'Ticker':9} {'Side':4} {'Qty':>4} {'Limit':>9} {'Stop':>9} {'Target':>9} {'R:R':>5} {'Cost':>11} {'%EQ':>5} {'Risk$':>8} {'Score':>6}  Verdict")
    for order, (reasons, calc) in zip(ticket.get("orders", []), results):
        side = side_of(order)
        if calc:
            pct = calc["cost"] / equity * 100
            stop = f"{calc['stop']:>9.2f}" if calc.get("stop") is not None else f"{'-':>9}"
            target = f"{calc['target']:>9.2f}" if calc.get("target") is not None else f"{'-':>9}"
            rr = f"{calc['rr']:>5.2f}" if calc.get("rr") is not None else f"{'-':>5}"
            risk = f"{calc['risk_usd']:>8,.2f}" if calc.get("risk_usd") is not None else f"{'-':>8}"
            score = f"{calc['score']:>6.1f}" if calc.get("score") is not None else f"{'-':>6}"
            print(
                f"{order['ticker']:9} {side:4} {order['qty']:>4} {calc['entry']:>9.2f} {stop} "
                f"{target} {rr} {calc['cost']:>11,.2f} {pct:>5.1f} "
                f"{risk} {score}  {'APPROVE' if not reasons else 'VETO'}"
            )
        else:
            print(f"{order['ticker']:9} {side:4} {order['qty']!s:>4} {'-':>9} {'-':>9} {'-':>9} {'-':>5} {'-':>11} {'-':>5} {'-':>8} {'-':>6}  VETO")
        for reason in reasons:
            print(f"    - {reason}")
    for skip in ticket.get("skips", []):
        print(f"{skip['ticker']:9} {skip.get('researcher_rating', ''):>10}  NO ACTION — {skip.get('reason')}")
    if code:
        print(f"\nConfirmation code: {code}   (re-run with --execute {code} to place the approved orders)")


def evaluate_ticket(ticket, ctx):
    """Apply per-order rules and shared portfolio gates without submitting orders."""
    results = [
        validate_sell(o, ctx) if side_of(o) == "SELL" else validate_order(o, ctx)
        for o in ticket.get("orders", [])
    ]
    approved_buys = [
        o for o, (r, _) in zip(ticket.get("orders", []), results)
        if not r and side_of(o) == "BUY"
    ]
    shared = portfolio_reasons(approved_buys, ctx) if approved_buys else []
    if shared:
        results = [
            (r + shared if not r and side_of(o) == "BUY" else r, c)
            for o, (r, c) in zip(ticket.get("orders", []), results)
        ]
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticket", required=True)
    parser.add_argument("--execute", metavar="CODE", help="code printed by the dry run")
    args = parser.parse_args()

    try:
        ticket = json.loads(Path(args.ticket).read_text())
        config = json.loads((DATA / "config.json").read_text())
    except OSError as error:
        sys.exit(f"ABORT: could not read ticket/config: {error}")
    except json.JSONDecodeError as error:
        sys.exit(f"ABORT: ticket/config is not valid JSON at line {error.lineno}, column {error.colno}: {error.msg}")

    try:
        validation.validate_ticket(ticket)
        validation.validate_config(config)
    except validation.ValidationError as error:
        sys.exit(f"ABORT: {error}")

    # Input structure is proven before the first account, CLI, or market-data call.
    verify_competition_account()
    now = datetime.now(job.ET)

    funds = job.fetch_funds()
    raw_positions = job.fetch_positions()
    held_tickers = [job.ticker_of(r) for r in raw_positions]
    tickers = [t for t in dict.fromkeys(held_tickers + [o.get("ticker") for o in ticket.get("orders", [])]) if t]
    snapshots = job.fetch_snapshots(tickers)
    positions = [p for p in job.build_positions(raw_positions, snapshots) if (job.num(p.get("shares")) or 0) > 0]

    equity = job.num(funds.get("total_asset"), 0)
    daily_dd = job.daily_drawdown(job.load_equity(), now.date().isoformat(), equity)
    breaker = daily_dd <= job.DAILY_DD_LIMIT_PCT
    ctx = {
        "config": config,
        "basket": {b["ticker"] for b in config.get("basket", [])},
        "snapshots": snapshots,
        "atr": {o["ticker"]: atr14(o["ticker"]) for o in ticket.get("orders", []) if side_of(o) == "BUY"},
        "held": {p["ticker"] for p in positions},
        "held_qty": {p["ticker"]: job.num(p.get("shares"), 0) for p in positions},
        "held_value": {p["ticker"]: job.num(p.get("market_value"), 0) for p in positions},
        "open_tickers": {o["ticker"] for o in job.build_orders(job.fetch_orders()) if job.is_open_order(o) and o.get("ticker")},
        "equity": equity,
        "cash": job.num(funds.get("balance"), 0),
        "risk_budget": equity * (BREAKER_RISK_PCT if breaker else MAX_RISK_PCT),
    }
    print(
        f"Equity ${equity:,.2f} · cash ${ctx['cash']:,.2f} · held {sorted(ctx['held']) or 'none'} · "
        f"open orders {sorted(ctx['open_tickers']) or 'none'} · daily drawdown {daily_dd:+.2f}% · "
        f"circuit breaker {'ACTIVE (risk halved)' if breaker else 'clear'}"
    )

    results = evaluate_ticket(ticket, ctx)

    code = confirmation_code(ticket)
    print_plan(ticket, results, code, "DRY RUN", equity)

    if not args.execute:
        return
    if args.execute != code:
        sys.exit(f"ABORT: confirmation code {args.execute} does not match {code} — the ticket changed since the dry run.")

    for skip in ticket.get("skips", []):
        log_decision({
            "timestamp": now.isoformat(timespec="seconds"),
            "ticker": skip["ticker"],
            "researcher_rating": skip.get("researcher_rating"),
            "thesis_summary": skip.get("reason"),
            "regime": skip.get("regime"),
            "scorecard_score": None,
            "risk_reward": None,
            "auditor_verdict": {"status": "vetoed", "reason": f"Executor did not propose a trade: {skip.get('reason')}"},
            "action_taken": "NO ACTION",
            "entry": None, "stop": None, "size_usd": None, "outcome": None,
        })

    for order, (reasons, calc) in zip(ticket.get("orders", []), results):
        if reasons:
            log_decision(order_log_entry(order, calc, "vetoed", "; ".join(reasons), now))
            print(f"VETOED {order['ticker']}: {'; '.join(reasons)}")
            continue
        try:
            response = place(order)
        except RuntimeError as error:
            log_decision(order_log_entry(order, calc, "approved", "All checks passed.", now) | {"action_taken": f"{side_of(order)} {order['qty']} @ {order['limit_price']:.2f} limit — BROKER ERROR", "outcome": None})
            sys.exit(f"STOPPED: {error}")
        log_decision(order_log_entry(order, calc, "approved", "All checks passed.", now))
        print(f"SUBMITTED {order['ticker']} {order['qty']} @ {order['limit_price']:.2f}: {json.dumps(response)[:300]}")

    print(f"\nLogged to {LOG.relative_to(job.ROOT)}. Run scripts/trading_job.py --mode premarket to refresh the dashboard.")


if __name__ == "__main__":
    main()
