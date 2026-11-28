# Hackathon Trading Dashboard

Static, no-backend dashboard for the Moomoo x Qoder AI Trading Agent
Challenge. It reads the JSON/JSONL files in `data/` and renders the account
summary, positions, open orders, equity curve, drawdown, and decision log
(see `../qoder_hackathon_strategy.md`). The repository can include real local
snapshots; the page also renders empty arrays and an empty decision log.

## Run it locally

From the project root:

```bash
python3 -m http.server 8787 --directory dashboard
# open http://localhost:8787
```

Any static HTTP server works. A plain `file://` open does not, because the
browser blocks `fetch()` of local files without a server.

## Credential-free fixture demo

From the project root, run:

```bash
python3 scripts/fixture_demo.py
```

This uses only bundled files under `tests/fixtures/` and the production
structural, order, and portfolio validation functions. It exercises valid BUY
and SELL tickets, prints a clear `FIXTURE ONLY` result and
`orders_submitted=0`, and makes no CLI, network, account, or broker calls. It
writes nothing and does not refresh or overwrite the dashboard's live data.

Run all offline tests, including the demo's no-network/no-write checks, with:

```bash
python3 -m unittest discover -s tests
```

## Data contract

| File | Written by | Shape |
| --- | --- | --- |
| `data/config.json` | One-time setup | Competition name, account label, start/end date, timezone, positive starting equity, non-empty unique basket, and ballast subset. Keep the account label and starting equity aligned with competition account `COMPETITION-PAPER`. |
| `data/account.json` | Each local `trading_job.py` run | `net_assets`, `cash`, `buying_power`, `realized_pnl`, `unrealized_pnl`, `max_drawdown_pct`, `circuit_breaker_active`, `last_updated`. Overwritten in place as a snapshot. |
| `data/positions.json` | Each local `trading_job.py` run | Array of positions: `ticker`, `shares`, `avg_entry`, `current_price`, `market_value`, `unrealized_pnl`, `stop_loss`, `rating`. Overwritten in place. |
| `data/open_orders.json` | Each local `trading_job.py` run | Array of resting orders: `ticker`, `side`, `order_type`, `qty`, `limit_price`, `status`, `placed_at`. Overwritten in place. |
| `data/equity_curve.json` | `trading_job.py --mode postclose` | Array of `{ "date": "YYYY-MM-DD", "equity": number, "drawdown_pct": number }`. A same-date retry replaces that date's point rather than duplicating it. |
| `data/decision_log.jsonl` | Confirmed `place_orders.py` runs and documented research reviews | Append-only, one JSON object per line, including vetoes. Dry runs add no rows. See `data/decision_log_schema.md`. |
| `data/broker_outcomes.jsonl` | Read-only `scripts/reconcile_outcomes.py` runs | Append-only broker evidence joined by `decision_timestamp` plus `ticker`: order ID, status, quantities, limit, average fill, source, and timestamps. Repeated states are not duplicated. |

Snapshot writes are atomic and idempotent. Decision and broker-evidence history are append-only;
do not rewrite it to repair or hide earlier decisions. SELL tickets proposed
by `exit_monitor.py` use the same dry-run and confirmation-code gate as BUY
tickets.

## Runtime and cloud boundaries

Run `python3 scripts/reconcile_outcomes.py` from the project root to append newly observed broker order states. It uses read-only order history, never changes decision rows, and places no orders.

The dashboard has no backend and reads only these static files. Qoder Cloud
Agent reports are separate artifacts and do not update this directory. The
read-only multi-agent workflow has fixture validation, but no cloud Executor;
order submission remains in local `scripts/place_orders.py` after human review
and a matching confirmation code.

Existing hosted schedules remain on the legacy agent and are
authentication-blocked pending user credential upload, mounting, and an
authenticated read-only validation. No cloud authentication, live scheduled
operation, or coordinator migration is claimed here.
