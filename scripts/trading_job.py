#!/usr/bin/env python3
"""Read-only reporting job for the Moomoo x Qoder competition account.

Pulls account state from the moomoo CLI and writes the files the dashboard
reads (dashboard/data/*.json), plus a markdown report per run.

Never places, modifies, or cancels an order. Trade decisions are logged
separately, by whatever proposes them.

  python3 scripts/trading_job.py --mode premarket
  python3 scripts/trading_job.py --mode postclose
  python3 scripts/trading_job.py --mode intraday
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dashboard" / "data"
REPORTS = ROOT / "dashboard" / "reports"

ACCOUNT = "5829931"
MARKET = "US"
BENCHMARK = "US.SPY"
ET = ZoneInfo("America/New_York")

MIN_TICKERS = 3
MAX_SINGLE_ASSET_PCT = 40.0
MIN_PRICE = 1.00
MIN_MCAP = 500_000_000
DAILY_DD_LIMIT_PCT = -3.0
DAILY_ORDER_CAP = 200
ORDER_TYPES = {1: "Limit", 2: "Market"}
ORDER_STATUSES = {
    0: "Unsubmitted", 1: "Waiting", 2: "Working", 3: "Submit failed",
    4: "Filled", 5: "Cancelled", 6: "Partially filled", 7: "Partial · cancelled",
    8: "Submitting",
}
TERMINAL_ORDER_STATUSES = {3, 4, 5, 7}


def cli_path():
    found = shutil.which("moomoo")
    if found:
        return found
    fallback = Path.home() / ".moomoo" / "bin" / "moomoo"
    if fallback.is_file():
        return str(fallback)
    sys.exit("moomoo CLI not found. Install: https://github.com/MoomooOpen/moomoo-cli")


def run_json(*args):
    proc = subprocess.run(
        [cli_path(), *args, "--format", "json"],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"{' '.join(args)} failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:400]}"
        )
    return json.loads(proc.stdout)


def num(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def rows(raw):
    """Normalise CLI list responses: [], {} or {'some_list': [...]}."""
    if raw is None or raw == {} or raw == []:
        return []
    if isinstance(raw, list):
        return [r for r in raw if isinstance(r, dict)]
    if isinstance(raw, dict):
        for value in raw.values():
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)]
        if all(isinstance(v, dict) for v in raw.values()):
            return list(raw.values())
    return []


def list_rows(command, *args):
    raw = run_json(command, *args)
    parsed = rows(raw)
    if not parsed and not is_empty_payload(raw):
        raise RuntimeError(
            f"unrecognised payload from '{' '.join((command, *args))}' — "
            f"refusing to report it as empty: {json.dumps(raw)[:300]}"
        )
    return parsed


def is_empty_payload(raw):
    if raw in (None, {}, []):
        return True
    lists = isinstance(raw, dict) and list(raw.values())
    return bool(lists) and all(isinstance(v, list) for v in lists) and not any(lists)


def pick(row, *keys):
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def normalise_ticker(value):
    """The CLI returns bare symbols on orders/positions ('TSLA'); config uses 'US.TSLA'."""
    if not value:
        return None
    value = str(value)
    return value if "." in value else f"{MARKET}.{value}"


def ticker_of(row):
    return normalise_ticker(pick(row, "code", "stock_code", "symbol", "ticker"))


def fetch_funds():
    return run_json("sim", "account", "funds", "-a", ACCOUNT)


def fetch_positions():
    return list_rows("sim", "position", "-a", ACCOUNT, "-m", MARKET)


def fetch_orders():
    return list_rows("sim", "order", "list", "-a", ACCOUNT, "-m", MARKET)


def fetch_snapshots(codes):
    if not codes:
        return {}
    raw = run_json("snapshot", *codes)
    items = raw.get("snapshot_list", []) if isinstance(raw, dict) else rows(raw)
    return {item["code"]: item for item in items if item.get("code")}


def build_positions(raw_positions, snapshots):
    out = []
    for row in raw_positions:
        ticker = ticker_of(row)
        shares = num(pick(row, "qty", "quantity", "shares"))
        avg_entry = num(pick(row, "cost_price", "avg_cost", "cost", "cost_price_avg"))
        snap = snapshots.get(ticker, {})
        last = num(snap.get("last_price")) or num(
            pick(row, "nominal_price", "last_price", "price", "cur_price")
        )
        market_value = num(pick(row, "market_val", "market_value", "mv"))
        if market_value is None and shares is not None and last is not None:
            market_value = shares * last
        pl = num(pick(row, "pl_val", "unrealized_pl", "pl", "profit"))
        if pl is None and avg_entry is not None and last is not None and shares is not None:
            pl = (last - avg_entry) * shares
        out.append(
            {
                "ticker": ticker,
                "shares": shares,
                "avg_entry": avg_entry,
                "current_price": last,
                "market_value": market_value,
                "unrealized_pnl": pl,
                "stop_loss": None,
                "rating": None,
            }
        )
    return out


def build_orders(raw_orders):
    sides = {1: "BUY", 2: "SELL"}
    out = []
    for row in raw_orders:
        side = pick(row, "trd_side", "side")
        placed_at = pick(row, "create_time", "placed_at", "order_time")
        stamp = num(placed_at)
        if stamp:
            placed_at = datetime.fromtimestamp(stamp / (1e6 if stamp > 1e14 else 1e3), ET).isoformat(timespec="seconds")
        raw_status = pick(row, "order_status", "status")
        status_code = int(num(raw_status)) if num(raw_status) is not None else None
        raw_type = pick(row, "order_type", "type")
        type_code = int(num(raw_type)) if num(raw_type) is not None else None
        out.append(
            {
                "ticker": ticker_of(row),
                "side": sides.get(side, side),
                "order_type": ORDER_TYPES.get(type_code, raw_type),
                "qty": num(pick(row, "qty", "quantity")),
                "filled_qty": num(pick(row, "cum_qty", "filled_qty", "filled_quantity"), 0),
                "limit_price": num(pick(row, "price", "limit_price")),
                "status": ORDER_STATUSES.get(status_code, raw_status),
                "status_code": status_code,
                "placed_at": placed_at,
            }
        )
    return out


def is_open_order(order):
    qty = num(order.get("qty"), 0)
    filled = num(order.get("filled_qty"), 0)
    if qty and filled >= qty:
        return False
    return order.get("status_code") not in TERMINAL_ORDER_STATUSES


def position_metadata():
    """Ticket rating plus the live (possibly trailed) stop from exit_monitor state."""
    metadata = {}
    for path in sorted((DATA / "tickets").glob("*.json")):
        try:
            ticket = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        for order in ticket.get("orders", []):
            if str(order.get("side", "BUY")).upper() != "BUY":
                continue
            ticker = normalise_ticker(order.get("ticker"))
            if ticker:
                metadata[ticker] = {
                    "stop_loss": num(order.get("stop")),
                    "rating": order.get("researcher_rating"),
                }
    try:
        state = json.loads((DATA / "trade_state.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    for ticker, saved in state.items():
        if num(saved.get("stop")) is not None:
            metadata.setdefault(ticker, {})["stop_loss"] = num(saved["stop"])
    return metadata


def load_equity():
    path = DATA / "equity_curve.json"
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def drawdown_series(points):
    peak = None
    for point in points:
        equity = num(point.get("equity"))
        if equity is None:
            continue
        peak = equity if peak is None else max(peak, equity)
        point["drawdown_pct"] = round((equity - peak) / peak * 100, 4) if peak else 0.0
    return points


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n")
    os.replace(tmp, path)


def daily_drawdown(equity_points, trade_date, net_assets):
    # Today's point is only appended in postclose mode; otherwise the last point is the prior close.
    prior = equity_points[:-1] if equity_points and equity_points[-1].get("date") == trade_date else equity_points
    if not prior:
        return 0.0
    prev = num(prior[-1].get("equity"))
    return (net_assets - prev) / prev * 100 if prev else 0.0


def evaluate(account, positions, config):
    findings = []
    equity = num(account.get("net_assets")) or 0.0
    basket = {b["ticker"] for b in config.get("basket", [])}

    for pos in positions:
        missing = [k for k in ("ticker", "shares", "market_value") if pos.get(k) is None]
        if missing:
            findings.append(
                f"CHECK unparsed position (missing {', '.join(missing)}): {pos} — "
                "CLI field names changed; rule checks below are unreliable"
            )
    live = [p for p in positions if (num(p.get("shares")) or 0) > 0]

    if basket:
        for pos in live:
            ticker = pos.get("ticker")
            if ticker and ticker not in basket:
                findings.append(
                    f"BREACH off-basket: {ticker} is not in the fixed basket — close it, do not add"
                )

    tickers = {p["ticker"] for p in live if p.get("ticker")}
    if live and len(tickers) < MIN_TICKERS:
        findings.append(
            f"BREACH position concentration: {len(tickers)} distinct ticker(s), "
            f"rule requires >= {MIN_TICKERS}"
        )

    ballast = set(config.get("ballast", []))
    if ballast and len(tickers) >= MIN_TICKERS and not (tickers & ballast):
        findings.append(
            "BREACH diversification floor: holding {} names with none of {} — "
            "at least one ballast name is required at 3+".format(
                len(tickers), ", ".join(sorted(ballast))
            )
        )

    for pos in positions:
        value = num(pos.get("market_value"))
        if value is not None and equity > 0:
            pct = value / equity * 100
            if pct > MAX_SINGLE_ASSET_PCT:
                findings.append(
                    f"BREACH single-asset cap: {pos['ticker']} is {pct:.1f}% of net assets "
                    f"(limit {MAX_SINGLE_ASSET_PCT:.0f}%)"
                )

    long_mv = num(account.get("long_market_value"))
    if long_mv is not None and equity > 0 and long_mv > equity:
        findings.append(
            f"BREACH leverage: long market value {long_mv:,.2f} exceeds net assets {equity:,.2f} "
            "— the strategy is cash-only, no margin"
        )

    starting = num(config.get("starting_equity"))
    if starting and equity and abs(equity - starting) / starting > 0.6:
        findings.append(
            f"CHECK net assets {equity:,.2f} vs starting {starting:,.2f} — "
            "unexpected gap, verify account and starting_equity"
        )

    return findings


def universe_check(snapshots):
    rows_out = []
    for ticker, snap in sorted(snapshots.items()):
        price = num(snap.get("last_price"))
        mcap = num(snap.get("total_market_val"))
        prev = num(snap.get("prev_close_price"))
        change = num(snap.get("change_rate"))
        if change is None and price is not None and prev:
            change = (price - prev) / prev * 100
        eligible = (
            price is not None
            and mcap is not None
            and price >= MIN_PRICE
            and mcap >= MIN_MCAP
            and not snap.get("suspension")
        )
        rows_out.append(
            {
                "ticker": ticker,
                "name": snap.get("name") or "",
                "price": price,
                "change_pct": change,
                "mcap_bn": round(mcap / 1e9, 1) if mcap else None,
                "volume_ratio": num(snap.get("volume_ratio")),
                "eligible": eligible,
            }
        )
    return rows_out


def render_report(mode, now_et, account, positions, orders, universe, findings, config):
    lines = [
        f"# {mode} report — {now_et:%Y-%m-%d %H:%M} ET",
        "",
        f"Account `{ACCOUNT}` · {config.get('account_label', '').replace(ACCOUNT, '').lstrip(' ·—')}",
        "",
        f"Tradable universe: fixed basket only — {len(config.get('basket', []))} names, "
        "see `dashboard/data/config.json`.",
        "",
        "## Account",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Net assets | ${num(account['net_assets'], 0):,.2f} |",
        f"| Cash | ${num(account['cash'], 0):,.2f} |",
        f"| Buying power (long) | ${num(account['buying_power'], 0):,.2f} |",
        f"| Unrealized P&L | ${num(account['unrealized_pnl'], 0):,.2f} |",
        f"| Realized P&L (derived) | ${num(account['realized_pnl'], 0):,.2f} |",
        f"| Max drawdown | {num(account['max_drawdown_pct'], 0):.2f}% |",
        f"| Circuit breaker | {'ACTIVE' if account['circuit_breaker_active'] else 'clear'} |",
        f"| Executed orders today | {account.get('executed_orders_today', 0)} / 200 |",
        "",
        "## Positions",
        "",
    ]
    if positions:
        lines += ["| Ticker | Shares | Avg entry | Last | Value | Unrl P&L |", "| --- | --- | --- | --- | --- | --- |"]
        for p in positions:
            lines.append(
                f"| {p['ticker']} | {p['shares']} | {p['avg_entry']} | "
                f"{p['current_price']} | {num(p['market_value'], 0):,.2f} | "
                f"{num(p['unrealized_pnl'], 0):,.2f} |"
            )
    else:
        lines.append("_Flat — no open positions._")

    lines += ["", "## Open orders", ""]
    if orders:
        for o in orders:
            lines.append(f"- {o['ticker']} {o['side']} {o['qty']} @ {o['limit_price']} ({o['status']})")
    else:
        lines.append("_None._")

    if universe:
        lines += ["", "## Basket", "", "| Ticker | Last | Chg % | Mcap $bn | Vol ratio | Eligible |", "| --- | --- | --- | --- | --- | --- |"]
        for row in universe:
            change = f"{row['change_pct']:+.2f}" if row["change_pct"] is not None else "—"
            lines.append(
                f"| {row['ticker']} | {row['price']} | {change} | "
                f"{row['mcap_bn'] if row['mcap_bn'] is not None else '—'} | "
                f"{row['volume_ratio'] if row['volume_ratio'] is not None else '—'} | "
                f"{'yes' if row['eligible'] else 'NO'} |"
            )

    lines += ["", "## Rule check", ""]
    lines += [f"- {finding}" for finding in findings] if findings else ["- No breaches detected."]
    lines += ["", "## Actions taken", "", "None — this job is read-only.", ""]
    return "\n".join(lines)


def session_date(now_et, mode):
    """Post-close before 16:00 ET belongs to the previous trading day, not today."""
    date = now_et.date()
    if mode == "postclose" and now_et.hour < 16:
        date -= timedelta(days=1)
        while date.weekday() >= 5:
            date -= timedelta(days=1)
    return date.isoformat()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["premarket", "postclose", "intraday"], required=True)
    parser.add_argument(
        "--skip-orders",
        action="store_true",
        help="Archival snapshot without the broker order list; preserves the previous open-order file and daily order counters.",
    )
    args = parser.parse_args()

    now_et = datetime.now(ET)
    trade_date = session_date(now_et, args.mode)
    config = json.loads((DATA / "config.json").read_text())

    funds = fetch_funds()
    raw_positions = fetch_positions()
    raw_orders = [] if args.skip_orders else fetch_orders()

    position_tickers = [ticker_of(row) for row in raw_positions]
    universe_tickers = [b["ticker"] for b in config.get("basket", [])]
    snapshots = fetch_snapshots(
        [t for t in dict.fromkeys(position_tickers + universe_tickers + [BENCHMARK]) if t]
    )

    positions = build_positions(raw_positions, snapshots)
    metadata = position_metadata()
    for position in positions:
        saved = metadata.get(position["ticker"], {})
        position["stop_loss"] = saved.get("stop_loss")
        position["rating"] = saved.get("rating")
    orders = build_orders(raw_orders)
    open_orders = [order for order in orders if is_open_order(order)]

    unrealized = sum(num(p["unrealized_pnl"], 0) for p in positions)
    starting = num(config.get("starting_equity"), 0)
    net_assets = num(funds.get("total_asset"), 0)
    realized = net_assets - starting - unrealized if starting else None

    equity_points = load_equity()
    today = {"date": trade_date, "equity": net_assets, "drawdown_pct": 0.0}
    if args.mode == "postclose":
        equity_points = [p for p in equity_points if p.get("date") != trade_date]
        equity_points.append(today)
        equity_points.sort(key=lambda p: p.get("date", ""))
    drawdown_series(equity_points)

    daily_dd = daily_drawdown(equity_points, trade_date, net_assets)
    breaker = daily_dd <= DAILY_DD_LIMIT_PCT

    account = {
        "net_assets": net_assets,
        "long_market_value": num(funds.get("long_mv")),
        "cash": num(funds.get("balance")),
        "buying_power": num(funds.get("max_power_long")),
        "realized_pnl": round(realized, 2) if realized is not None else None,
        "unrealized_pnl": round(unrealized, 2),
        "max_drawdown_pct": round(min((p["drawdown_pct"] for p in equity_points), default=0.0), 4),
        "circuit_breaker_active": breaker,
        "last_updated": now_et.isoformat(timespec="seconds"),
    }

    findings = evaluate(account, positions, config)
    if args.skip_orders:
        previous = json.loads((DATA / "account.json").read_text()) if (DATA / "account.json").exists() else {}
        account["orders_today"] = previous.get("orders_today")
        account["executed_orders_today"] = previous.get("executed_orders_today")
        executed_today = 0
        findings.append(
            "NOTE broker order list unavailable (--skip-orders): open-order snapshot and daily order counters preserved from the previous refresh"
        )
    else:
        today_orders = [o for o in orders if (o.get("placed_at") or "").startswith(trade_date)]
        executed_today = sum(1 for o in today_orders if (o.get("filled_qty") or 0) > 0)
        account["orders_today"] = len(today_orders)
        account["executed_orders_today"] = executed_today
    if executed_today >= DAILY_ORDER_CAP:
        findings.append(
            f"BREACH daily order cap: {executed_today} executed orders today (cap {DAILY_ORDER_CAP}) — no more orders today"
        )
    elif executed_today >= DAILY_ORDER_CAP * 0.9:
        findings.append(f"CHECK daily order cap: {executed_today}/{DAILY_ORDER_CAP} executed orders today")
    universe = universe_check({k: v for k, v in snapshots.items() if k in universe_tickers})

    write_json(DATA / "account.json", account)
    write_json(DATA / "positions.json", positions)
    if not args.skip_orders:
        write_json(DATA / "open_orders.json", open_orders)
    write_json(DATA / "equity_curve.json", equity_points)

    report = render_report(
        args.mode, now_et, account, positions, open_orders, universe, findings, config
    )
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS / f"{trade_date}-{args.mode}.md"
    report_path.write_text(report)

    print(report)
    print(f"\nWrote {report_path.relative_to(ROOT)} and dashboard/data/*.json")


if __name__ == "__main__":
    main()
