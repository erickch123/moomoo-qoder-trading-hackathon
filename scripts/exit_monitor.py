#!/usr/bin/env python3
"""Read-only exit monitor for the competition paper account.

Checks every open position against the strategy's exit rules (§6, §8):
hard stop, take-profit target, breakeven stop at +1.5 ATR, 50% scale-out
at +2.0 ATR with a 1.5 ATR trailing stop on the remainder, and the
2-trading-day time-stop / close below 10 EMA.

Stops are NOT resting broker orders — the CLI has no stop-order type.
This script only *proposes* exits: it writes a SELL ticket that
place_orders.py can execute after the usual dry-run + confirmation code.

  python3 scripts/exit_monitor.py

State (entry ATR, current stop, scale-out flag) persists in
dashboard/data/trade_state.json. Proposed sells go to
dashboard/data/tickets/YYYY-MM-DD-exits.json.

Scale-out state is fill-aware: a proposed, approved, or submitted SELL is
never treated as a fill. `scaled_out` becomes true only when the actual
held quantity shows the full scale-out quantity has left the position, and
a genuinely open SELL suppresses duplicate proposals. The daily ticket is
rewritten idempotently; this monitor never appends decision-log rows.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import trading_calendar as calendar
import trading_job as job

DATA = job.DATA
STATE = DATA / "trade_state.json"
TICKETS = DATA / "tickets"

BREAKEVEN_ATR = 1.5
SCALE_OUT_ATR = 2.0
TRAIL_ATR = 1.5
TIME_STOP_DAYS = 2
MARKETABLE_DISCOUNT = 0.995


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def ticket_levels():
    """Latest BUY ticket levels per ticker, newest ticket file wins."""
    levels = {}
    for path in sorted(TICKETS.glob("*.json")):
        for order in load_json(path, {}).get("orders", []):
            if order.get("side", "BUY").upper() == "BUY" and order.get("ticker"):
                levels[order["ticker"]] = order
    return levels


def daily_bars(ticker):
    bars = job.run_json("kline", ticker, "-n", "60")["kline_list"]
    return sorted(bars, key=lambda b: b["time_key"])


def ema(closes, period):
    k = 2 / (period + 1)
    value = closes[0]
    for close in closes[1:]:
        value = close * k + value * (1 - k)
    return value


def atr14(bars):
    true_ranges = [
        max(b["high_price"] - b["low_price"], abs(b["high_price"] - prev["close_price"]), abs(b["low_price"] - prev["close_price"]))
        for prev, b in zip(bars, bars[1:])
    ]
    if len(true_ranges) < 14:
        raise RuntimeError(f"only {len(true_ranges)} daily bars — cannot compute ATR14")
    return sum(true_ranges[-14:]) / 14


def trading_days_since(fill_date, today, session_dates):
    return calendar.trading_days_since(fill_date, today, session_dates)


def completed_session_cutoff(now, session_dates):
    sessions = calendar.normalise_sessions(session_dates)
    cutoff = now.date()
    if cutoff in sessions and now.hour < 16:
        cutoff -= timedelta(days=1)
    return calendar.latest_session_on_or_before(cutoff, sessions)


def write_exit_ticket(sells, today):
    """Idempotent daily proposal: fixed path, deterministic content, atomic write."""
    ticket = {"orders": sells, "skips": [], "generated_by": "exit_monitor", "date": today.isoformat()}
    path = TICKETS / f"{today.isoformat()}-exits.json"
    job.write_json(path, ticket)
    return path


def evaluate_position(position, levels, state, bars, last, today, open_sells=None, session_dates=None, completed_through=None):
    """Returns (actions, sells). actions describe state changes; sells are orders.

    open_sells maps ticker -> unfilled quantity on genuinely open SELL orders.
    Scale-out progress is derived from the actual held quantity, never from
    the existence of a ticket or an approved/submitted order.
    """
    ticker = position["ticker"]
    qty = int(position["shares"])
    entry = job.num(position["avg_entry"])
    if entry is None or qty <= 0:
        return [f"{ticker}: unparsed entry/qty — manage manually"], []

    ticket = levels.get(ticker)
    saved = state.get(ticker, {})
    atr = saved.get("atr") or atr14(bars)
    stop = job.num(saved.get("stop")) or (job.num(ticket.get("stop")) if ticket else None)
    target = job.num(saved.get("target")) or (job.num(ticket.get("target")) if ticket else None)
    if stop is None:
        return [f"{ticker}: no stop on record (no matching ticket) — manage manually"], []
    fill_date = saved.get("fill_date") or today.isoformat()
    highest = max(job.num(saved.get("highest"), entry), last)
    open_qty = job.num((open_sells or {}).get(ticker), 0) or 0

    new_state = {
        "entry": entry, "atr": atr, "stop": stop, "target": target,
        "fill_date": fill_date, "highest": highest,
        "scaled_out": saved.get("scaled_out", False),
        "initial_qty": saved.get("initial_qty", qty),
    }
    ema10 = ema([b["close_price"] for b in bars], 10)
    days_held = trading_days_since(fill_date, completed_through or today, session_dates)
    current_days_held = trading_days_since(fill_date, today, session_dates)
    marketable = round(last * MARKETABLE_DISCOUNT, 2)

    actions, sells = [], []
    # Reconcile from actual holdings even when a full exit fires below.
    initial_qty = int(saved.get("initial_qty") or (2 * qty if saved.get("scaled_out") else qty))
    scale_qty = int(saved.get("scale_qty") or initial_qty // 2)
    sold = max(0, initial_qty - qty)
    scaled_out = 1 <= scale_qty <= sold
    if saved.get("scaled_out", False) != scaled_out:
        actions.append(
            f"reconcile scaled_out -> {scaled_out}: held {qty} of initial {initial_qty}, "
            f"scale-out fills {sold}/{scale_qty}"
        )
    new_state.update({"initial_qty": initial_qty, "scale_qty": scale_qty, "scaled_out": scaled_out})

    def sell(sell_qty, reason):
        return {
            "ticker": ticker, "side": "SELL", "qty": sell_qty,
            "limit_price": marketable, "thesis_summary": reason,
            "regime": saved.get("regime") or (ticket or {}).get("regime"),
        }

    def exit_all(reason):
        state[ticker] = new_state
        if open_qty > 0:
            return actions + [f"{ticker}: {reason} — {open_qty:g} share(s) already on an open SELL; "
                              "no duplicate ticket, review the open order manually"], []
        return actions, [sell(qty, reason)]

    if last <= stop:
        return exit_all(f"STOP: last {last:.2f} <= stop {stop:.2f}")
    if target is not None and last >= target:
        return exit_all(f"TARGET: last {last:.2f} >= target {target:.2f}")
    if days_held >= TIME_STOP_DAYS and last <= entry:
        return exit_all(f"TIME-STOP: {days_held} trading days, last {last:.2f} <= entry {entry:.2f}")
    if last < ema10 and current_days_held >= 1:
        return exit_all(f"10 EMA broken: last {last:.2f} < EMA10 {ema10:.2f} after {current_days_held} day(s)")

    remaining = scale_qty - sold
    if not scaled_out and remaining >= 1 and last >= entry + SCALE_OUT_ATR * atr:
        reason = f"SCALE-OUT 50%: last {last:.2f} >= entry + {SCALE_OUT_ATR} ATR ({entry + SCALE_OUT_ATR * atr:.2f})"
        if open_qty > 0:
            actions.append(f"scale-out pending: open SELL working, {remaining} share(s) left to scale — no duplicate")
        else:
            if sold:
                reason += f" (remaining {remaining} of {scale_qty} after partial fills)"
            sells.append(sell(remaining, reason))
            actions.append(f"proposed scale-out SELL {remaining}; scaled_out stays False until {scale_qty} share(s) actually fill")
    if stop < entry and highest >= entry + BREAKEVEN_ATR * atr:
        new_state["stop"] = stop = entry
        actions.append(f"stop -> breakeven {entry:.2f}")
    if scaled_out or last >= entry + SCALE_OUT_ATR * atr:
        trail = highest - TRAIL_ATR * atr
        if trail > stop:
            new_state["stop"] = round(trail, 2)
            actions.append(f"trailing stop -> {trail:.2f}")

    new_state["highest"] = highest
    state[ticker] = new_state
    if not actions:
        be_level = entry + BREAKEVEN_ATR * atr
        scale_level = entry + SCALE_OUT_ATR * atr
        actions.append(
            f"hold: stop {stop:.2f}, target {target if target is not None else '—'}, "
            f"breakeven at {be_level:.2f}, scale-out at {scale_level:.2f}, "
            f"EMA10 {ema10:.2f}, current day {current_days_held}, completed sessions {days_held}"
        )
    return actions, sells


def main():
    now = datetime.now(job.ET)
    today = now.date()
    raw_positions = job.fetch_positions()
    live = [r for r in raw_positions if (job.num(job.pick(r, "qty", "quantity", "shares")) or 0) > 0]
    tickers = [job.ticker_of(r) for r in live]
    snapshots = job.fetch_snapshots([t for t in tickers if t])
    positions = job.build_positions(live, snapshots)

    levels = ticket_levels()
    state = load_json(STATE, {})
    sessions = ()
    completed_through = None
    if positions:
        current_tickers = {p["ticker"] for p in positions}
        fill_dates = [
            datetime.strptime(saved["fill_date"], "%Y-%m-%d").date()
            for ticker, saved in state.items()
            if ticker in current_tickers and saved.get("fill_date")
        ]
        earliest_fill = min(fill_dates, default=today)
        sessions = calendar.fetch_us_sessions(earliest_fill - timedelta(days=14), today)
        completed_through = completed_session_cutoff(now, sessions)
    open_sells = {}
    for order in job.build_orders(job.fetch_orders()):
        if order.get("side") == "SELL" and order.get("ticker") and job.is_open_order(order):
            remaining = (job.num(order.get("qty"), 0) or 0) - (job.num(order.get("filled_qty"), 0) or 0)
            if remaining > 0:
                open_sells[order["ticker"]] = open_sells.get(order["ticker"], 0) + remaining
    all_sells = []
    print(f"Exit monitor — {now:%Y-%m-%d %H:%M} ET · paper account {job.ACCOUNT} (read-only)")
    if not positions:
        print("No open positions.")
    for position in positions:
        ticker = position["ticker"]
        last = job.num(position["current_price"])
        if last is None:
            print(f"{ticker}: no price — skipped")
            continue
        bars = daily_bars(ticker)
        actions, sells = evaluate_position(
            position, levels, state, bars, last, today, open_sells=open_sells,
            session_dates=sessions, completed_through=completed_through,
        )
        print(f"\n{ticker}  qty {position['shares']:g}  entry {position['avg_entry']}  last {last:.2f}  "
              f"P&L {job.num(position['unrealized_pnl'], 0):+,.2f}")
        for action in actions:
            print(f"  {action}")
        for order in sells:
            print(f"  PROPOSE SELL {order['qty']} @ {order['limit_price']:.2f} — {order['thesis_summary']}")
        all_sells.extend(sells)

    closed = set(state) - {p["ticker"] for p in positions}
    for ticker in closed:
        del state[ticker]
    job.write_json(STATE, state)

    if all_sells:
        path = write_exit_ticket(all_sells, today)
        print(f"\nWrote {path.relative_to(job.ROOT)}")
        print(f"Review: python3 scripts/place_orders.py --ticket {path.relative_to(job.ROOT)}")
    else:
        print("\nNo exits proposed.")


if __name__ == "__main__":
    main()
