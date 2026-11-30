# Moomoo x Qoder AI Trading Agent Challenge

A working submission package for the Moomoo x Qoder AI Trading Agent Challenge: a long-only, cash-only US equity agent on Moomoo competition paper account `5829931`, built as a read-only research pipeline plus a human-gated local executor. The trading window ran 2026-11-17 through 2026-11-27; final paper net assets were **$103,763.95** (+3.76%).

Start here:

- [SUBMISSION.md](SUBMISSION.md) — what was submitted, evidence index, and claim boundaries.
- [qoder_hackathon_strategy.md](qoder_hackathon_strategy.md) — strategy thesis, entry gates, and risk design.
- [AGENTS.md](AGENTS.md) — verified architecture, script versions, cloud-agent IDs, and operating rules.
- `submission/Moomoo_Qoder_Submission.pptx` — 10-slide submission deck.
- `submission/moomoo-qoder-trading-agent.zip` — packaged copy of this repository.
- Deck published on Qoder Sites (public): https://moomoo-qoder-submission-deck-j78mz7mc1kl.qoder.website — rendered from the same .pptx; source in `deck-site/`.

## Two ways to run it

### Offline, reproducible, no credentials (start here)

Requires Python 3.11+ and only the standard library. No network, no moomoo CLI, no account access.

```bash
python3 -m unittest discover -s tests       # expect 91 tests, OK
python3 scripts/fixture_demo.py             # expect FIXTURE ONLY, orders_submitted=0
python3 -m http.server 8787 --directory dashboard
# open http://localhost:8787
```

The fixture demo proves the rule engine and report path with synthetic data only. The dashboard reads the frozen JSON and markdown in `dashboard/`; it will show the real paper account number until you switch it to `public-dashboard/`, which uses `COMPETITION-PAPER`.

### Live read-only, with your own credentials

Live use requires your own moomoo CLI, OAuth sign-in, and competition paper account. Nothing is bundled here.

```bash
moomoo auth status --format json
moomoo check --format json
python3 scripts/trading_job.py --mode premarket
python3 scripts/trading_job.py --mode intraday
python3 scripts/trading_job.py --mode postclose
python3 scripts/exit_monitor.py
python3 scripts/reconcile_outcomes.py
```

All five commands are read-only with respect to the broker. `reconcile_outcomes.py` appends only newly observed broker order states to `dashboard/data/broker_outcomes.jsonl`.

The only broker-writing entry point is `scripts/place_orders.py`, and it is deliberately two-step:

```bash
python3 scripts/place_orders.py --ticket dashboard/data/tickets/TICKET.json
python3 scripts/place_orders.py --ticket dashboard/data/tickets/TICKET.json --execute CODE
```

The dry run prints the exact ticker, side, quantity, and limit. The second command only succeeds with the confirmation code for that unchanged ticket; any edit invalidates the code. No ticket was executed in this package's final state.

## What is in the package

| Path | Contents |
| --- | --- |
| `scripts/trading_job.py` | Read-only premarket/intraday/postclose reporter; writes account, position, order, equity, and report snapshots |
| `scripts/exit_monitor.py` | Read-only exit evaluation; writes state and proposed SELL tickets only |
| `scripts/reconcile_outcomes.py` | Read-only broker-history reconciliation; appends evidence, never decisions or orders |
| `scripts/place_orders.py` | Only broker-writing path; identical-ticket dry run plus confirmation code |
| `scripts/validation.py`, `scripts/trading_calendar.py` | Rule gate and session-calendar helpers |
| `scripts/fixture_demo.py` | Credential-free end-to-end demo on synthetic fixtures |
| `scripts/package_submission.py` | Builds the submission ZIP, excluding git metadata, caches, and credentials |
| `tests/` | 91 offline tests covering rules, exits, reconciliation, calendar, and fixtures |
| `dashboard/` | Static dashboard, snapshots, decision log, tickets, reports, and evidence captures |
| `public-dashboard/` | Redacted copy for sharing; account number replaced with `COMPETITION-PAPER` |
| `qca-skills/` | 11 packaged Moomoo skill ZIPs used by the cloud Researcher agent |
| `submission/` | Final deck and generated archive |

Build the archive yourself:

```bash
python3 scripts/package_submission.py
```

It writes `submission/moomoo-qoder-trading-agent.zip`, prints every included path, reports any text file that still names the paper account, and leaves those files in place for a private submission. Use `public-dashboard/` instead of `dashboard/` if you share a rendered dashboard outside the competition.

## Strategy and risk in one screen

- Universe: the ten tickers in `dashboard/data/config.json`, with JPM, XOM, UNH, and COST as ballast. Trade nothing else.
- Entry gates: rating Overweight or Hold, score >= 70, reward:risk >= 1.8, stop within 1.5 ATR, no duplicate held/open BUY.
- Sizing: Overweight <= 20% and Hold <= 8% of net assets, each asset <= 40%, at least 10% cash after BUY fills, at least three names when invested including one ballast name.
- Per-trade risk: <= 1.5% of equity, halved to 0.75% while the daily circuit breaker is active.
- Exits: monitored stop and target levels, not resting broker orders; no shorting, no margin, no options.
- Order cap: 200 executed orders per day.

## Results and evidence

Final frozen paper snapshot at the 2026-11-27 close:

| Item | Value |
| --- | --- |
| Net assets | $103,763.95 |
| Return on $100,000 | +3.76% |
| Cash | $55,166.59 (53.17%) |
| Invested | $48,597.36 |
| Unrealized P&L | +$3,766.92 |
| Realized P&L | -$2.97 |
| Positions | AAPL 57, COST 18, TSLA 21 |
| Decisions | 17 recorded, 3 approved and submitted, 14 vetoed / NO ACTION |

All three submitted buys are linked to their actual broker orders and fills through `dashboard/data/broker_outcomes.jsonl`. The COST limit of 1058.00 filled at an average of 954.08; this anomaly is recorded as unresolved, not explained away.

Verified at freeze: 91/91 offline tests, fixture demo pass, broker reconciliation appended 0 new events with 0 unmatched submissions. After the competition close, `moomoo sim order list` returns a backend business error while funds, positions, and order history still respond, so the final snapshot used the documented archival flag `--mode postclose --skip-orders` and the exit monitor was not rerun.

## What is not claimed

- No authenticated cloud automation. The Qoder Cloud Agents workflow was validated on fixtures (`fixture_valid`) and failed closed on real data (`vetoed`, `orders_submitted=0`) because the macOS-encrypted token cannot decrypt in a fresh Linux sandbox.
- No migrated schedules. The three legacy scheduled deployments remain unauthenticated and unmigrated.
- No independent human-approval chain or ticket-hash ledger. Approval is a user review step; the repository records tickets and broker evidence, not a separate approval audit trail.
- The private dashboard site is not a public link; it stays access-controlled.
- Past paper performance is not a forecast.

## Safety rules for reuse

Use only a competition paper account with `account_type` 2. Never point these scripts at a live account. Keep tokens, OAuth callback URLs, and credential contents out of chat, logs, reports, tickets, screenshots, and commits. `scripts/place_orders.py` is the only order path, and every order needs its own dry run and matching confirmation code.
