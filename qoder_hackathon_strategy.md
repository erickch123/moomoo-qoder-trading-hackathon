# Hackathon Autonomous Trading Strategy (Qoder Agent + moomoo MCP)

A regime-adaptive, cross-sectional momentum and microstructure execution strategy designed for a **1-week paper trading hackathon** (Moomoo × Qoder AI Trading Agent Challenge) using **moomoo MCP**, built in Qoder's native **Researcher / Executor / Risk Auditor** sub-agent pattern per the Participant Handbook (§8.2, §9).

**No external research pipeline.** Research is done live, inside Qoder, by the Researcher sub-agent using the official `moomoo-skill`'s quotes/news/sentiment/unusual-activity tools. The structure below is *inspired by* a TradingAgents-style bull/bear/risk debate, but nothing in this strategy depends on calling an outside pipeline at runtime — that would be a fragile dependency with no benefit, and the handbook's own recommended architecture already gives you the same separation of concerns natively.

**Long only. No leverage. No shorting.** Competition paper account only — see the hard rule in §1.

---

## 0. Agent Architecture (Qoder Forward Mode)

The cloud workflow is read-only: a Coordinator delegates to a Researcher and an independent Risk Auditor. Execution is a separate local, human-gated path; there is no cloud Executor.

| Component | Role | Market/broker access |
| :--- | :--- | :--- |
| **Researcher** | Screens the candidate basket, runs the live bull/bear/net-rating pass (§2), and ranks by relative strength. Never places orders. | Read-only research skills when authentication is available |
| **Local executor** | Runs the Regime Router (§3), Microstructure Filter (§4), and Scorecard (§5), then writes a ticket. `place_orders.py` performs a dry run and submits only after human review of the exact order details plus a matching confirmation code. | Local CLI dry run + human-gated paper-account orders |
| **Risk Auditor** | Independently reviews every proposed trade against §6 limits and returns approved, vetoed, or fixture-valid. Approval is only a proposal for human review, never authority to submit. | Read-only; no shell or broker |

The Coordinator reconciles Researcher and Risk Auditor outputs into a human-review proposal and fails closed on missing authentication or malformed output. It has no broker tool. Cloud agents do not initiate OAuth; the user personally uploads and mounts any required auth/config files.

**Version discipline.** Record cloud agent/skill versions and local script hashes used for each run so behavior can be reviewed and replayed. No cloud component places orders.

---

## 1. Environment & moomoo MCP Safety Rules

- **Paper Trading Only**: Orders use only the CLI's `sim order` commands for competition account `5829931`; no live order command is permitted.
- **Competition account is mandatory, not preferred.** `moomoo sim account list` must contain account `5829931` with `account_type == 2` (competition); `scripts/place_orders.py` aborts otherwise. **If no competition account is found: halt and alert — do not fall back to any other paper account.** Per the Participant Handbook §2: *"Trades made in any other paper trading account do not count toward your challenge ranking."* A silent fallback to a different paper account would produce trades that simply don't score.
- **Always read fresh**: the moomoo CLI has no cache flag; every script run queries funds, positions, and orders live before deciding anything, so decisions never use stale data.
- **Ticker Format**: Always use full market prefixes (e.g., `US.NVDA`, `US.AAPL`, `US.SPY`). The CLI returns bare symbols (`TSLA`) on orders/positions; `trading_job.normalise_ticker()` maps them back to `US.*` before any comparison.
- **No trade unlocking**: paper trading through the CLI needs none; there is no unlock step in any script.

---

## 2. Universe Selection & Live Research (Researcher sub-agent)

### 2.1 Candidate basket — fixed whitelist

The tradable universe is **exactly these ten US names, and nothing else**. No screeners, no ETFs, no options, no leveraged products, no intraday additions. The list is declared once in `dashboard/data/config.json` (`basket`); that file is authoritative, and both the job script and the dashboard read it — do not restate the tickers anywhere that could drift.

| Ticker | Sector | Role |
| :--- | :--- | :--- |
| `US.AAPL` | Tech hardware | Low-beta anchor |
| `US.MSFT` | Tech / cloud | Low-beta anchor |
| `US.NVDA` | Semiconductors | High-beta momentum |
| `US.META` | Ad-tech | High-beta momentum |
| `US.AMZN` | E-commerce / cloud | Mixed beta |
| `US.JPM` | Financials | Low correlation to tech |
| `US.XOM` | Energy | Low correlation to tech |
| `US.UNH` | Healthcare | Defensive |
| `US.COST` | Staples | Defensive |
| `US.TSLA` | EV / momentum | Highest beta |

All ten pass the eligible-universe gate (share price ≥ USD 1.00, market cap ≥ USD 500 million) as of 2026-11-23. A position in any ticker outside this list is an **off-basket breach** — close it, do not average into it, and log the violation.

**Known concentration risk:** seven of the ten are US mega-cap technology with high pairwise correlation, so a three-name portfolio will almost certainly be one factor bet. The sector labels above are marketing, not risk buckets; size accordingly and say so in the write-up rather than pretending the names are diversified.

### 2.2 Live bull/bear/rating pass — the distilled-TradingAgents step
For each candidate, before any technical check, the Researcher reasons through three questions using moomoo-skill's **news**, **sentiment**, and **unusual-activity** tools — generated fresh each session, not read from any external file:

1. **Bull case** — strongest reason to be long this week (earnings trend, margin direction, sector tailwind, unusual positive activity).
2. **Bear case** — strongest reason against (valuation stretch, decelerating growth, unresolved risk, unusual negative activity).
3. **Net call** — **Rating**: Overweight / Hold / Underweight, plus a one-paragraph **Thesis** and an explicit **stop/add price level** (exact number, never a range).

**Underweight tickers are excluded from the candidate basket outright** — no shorting, so there's nothing to do with a bearish call except skip it.

### 2.3 Rank
Rank the remaining (Overweight/Hold) tickers by relative strength — intraday % vs. benchmark index, plus volume ratio vs. 20-day average. Only run deep execution checks (§3–§5) on the **top 3–5 leaders**.

---

## 3. Market-Regime Router (Executor)

Before evaluating an entry, classify each candidate ticker into one of three regimes using Daily + 60m + 15m K-lines:

| Regime | Detection Criteria | Playbook |
| :--- | :--- | :--- |
| **1. Trend / Momentum** | Price > intraday VWAP, `10 EMA > 50 SMA`, expanding volume | **Pullback-to-VWAP / Breakout**: Enter on shallow pullbacks toward VWAP or `10 EMA`; trail with ATR. |
| **2. Range / Mean-Reversion** | Flat `50 SMA`, price touching Bollinger Upper/Lower Band (`20, 2`) with `RSI(14) > 70` or `< 30` | **Band-Fade**: Fade extremes back toward the `20 SMA` middle band with tight stops outside the band. |
| **3. Event / High-Volatility** | `ATR(14)` > 1.5x its 20-day average or major breaking news | **Reduced-Size Drift or Flat**: Cut position risk by 50%, or stay flat until post-news structure stabilizes. |

---

## 4. Real-Time Microstructure Filter (moomoo MCP)

Use moomoo's real-time market data as an execution gate before placing any order:

- **Snapshot & VWAP**: Treat the live `moomoo snapshot` price as the single source of truth. Do not chase longs extended more than `2.0 * ATR(14)` above `10 EMA`.
- **Order Book (`moomoo order-book`)**: Check bid/ask spread and depth imbalance. Avoid market orders in wide spreads; place **limit orders** inside or near the bid/ask.
- **Capital Flow**: Confirm net capital inflow / volume surge supports the trade direction.

---

## 5. Quantitative 0–100 Decision Scorecard (Executor, gates execution)

Only execute trades that score **>= 70 / 100**, have a **Risk/Reward ratio >= 1.8 : 1**, AND pass the Risk Auditor (§0, §6):

| Component | Weight | Scoring Criteria |
| :--- | :---: | :--- |
| **Multi-Timeframe Trend & Momentum** | **35%** | Alignment of `10 EMA`, `50 SMA`, `MACD` histogram direction, and `RSI(14)` (not exhausted). |
| **Intraday Flow & Liquidity** | **25%** | Volume ratio > 1.2x average, price holding VWAP, supportive order-book/capital flow. |
| **Research Rating (Researcher, §2.2)** | **20%** | Overweight = 20 pts; Hold = 10 pts; **Underweight = hard disqualify, score forced to 0 regardless of other components** (redundant with §2.2's exclusion, kept as a second gate in case a Rating changes between the scan and execution). |
| **Risk / Reward Geometry** | **20%** | `(Target - Entry) / (Entry - Stop) >= 1.8` using exact ATR and support/resistance levels. |

---

## 6. Risk Management & Hackathon Portfolio Rules

### Position Sizing & Exact Price Levels
- **Absolute Levels Only**: Always specify `Entry Price`, `Stop Loss`, and `Take Profit` as exact numbers in the quote currency (never percentages or ranges).
- **Max position cap set by Research Rating**: Overweight → up to 15–20% of account equity; Hold → up to 8% of account equity. This is a ceiling, not a target.
- **ATR risk sizing within that cap**:
  ```text
  Shares = floor((Account_Equity * Risk_Pct) / abs(Entry_Price - Stop_Loss))
  ```
  Risk **1.0%–1.5%** of total account equity per trade. If the ATR-sized position would exceed the Rating cap above, reduce share count to fit the cap.
- **Stop Loss — use the tighter of two**: `Entry - 1.5 * ATR(14)` (or just below nearest structural support) **vs.** the Researcher's stated stop level from §2.2. Use whichever is closer to entry.
- **Long only, no leverage, no margin.**

### Portfolio & Contest Circuit Breakers
- **Max Concurrent Positions**: **4–5** positions max; keep at least **10%–15% cash** buffer at all times.
- **Sector / Correlation Cap**: Maximum **2 positions** in the same sector/theme.
- **Diversification floor**: at **3 or more** positions, at least one must be a ballast name — `US.JPM`, `US.XOM`, `US.UNH`, or `US.COST` (declared as `ballast` in `dashboard/data/config.json`). Three mega-cap tech names alone is a single factor bet, and the sector cap above will not catch it because the labels differ.
- **Drawdown Circuit Breaker**: After **2 consecutive losing trades** or a **-3.0% daily drawdown**, automatically halve risk per trade to **0.75%** for the next 24 hours.
- **1-Week Hackathon Time-Stop**: If a position fails to move favorably within **2 trading days** or closes below its `10 EMA` / stop-loss, exit and rotate capital.
- **Scaling Out**: Move stop-loss to **breakeven** at `+1.5 * ATR(14)`; take **50% partial profit** at `+2.0 * ATR(14)` and trail the remainder with a `1.5 * ATR(14)` stop.

---

## 7. Risk Auditor Checklist (separate session)

Before any Executor order is placed, the Risk Auditor independently verifies:

1. Account is the **competition** paper account (§1).
2. Scorecard score >= 70 and R:R >= 1.8:1 (§5).
3. Position size respects the Rating cap and ATR sizing (§6).
4. Max concurrent positions, sector cap, and cash buffer are not breached (§6).
5. Circuit breaker is not currently active; if it is, risk-per-trade is halved.
6. Stop level recorded matches the tighter-of-two rule (§6).

Any failure → **veto**, logged with reason (§9). End of day, the Risk Auditor writes a drawdown report: realized/unrealized P&L, max intraday drawdown, circuit-breaker status, and any vetoes issued.

---

## 8. Execution & Daily Operating Loop (what actually runs)

The execution loop is local Python + the moomoo CLI. Three hosted schedules remain attached to the legacy cloud agent, but they are **authentication-blocked** until the user personally uploads and mounts the required auth/config files and one authenticated read-only validation succeeds. They are not live automation to rely on, and they have not been migrated to the multi-agent coordinator. Four local scripts in `scripts/`:

- `trading_job.py --mode premarket|intraday|postclose` — **read-only**. Pulls funds, positions, orders, and snapshots; checks every portfolio rule; writes `dashboard/data/*.json` and a markdown report per run. Also counts executed orders against the 200/day cap.
- `exit_monitor.py` — **read-only**. Checks each open position against stop, target, breakeven (+1.5 ATR), 50% scale-out (+2.0 ATR) with 1.5 ATR trail, 2-trading-day time-stop, and 10 EMA breaks. State persists in `dashboard/data/trade_state.json`. It only *proposes* exits, written as a SELL ticket to `dashboard/data/tickets/<date>-exits.json`. Stops are never resting broker orders (the CLI has no stop-order type).
- `place_orders.py --ticket <file> [--execute CODE]` — the only path that touches the broker. It parses and structurally validates the ticket and config **before** verifying account `5829931` or making any CLI/market call. Dry-run by default; `--execute` requires the confirmation code printed by the identical ticket's dry run, which changes if any side/qty/level changes. It validates every §5–§7 gate per order and per projected book, then places RTH limit orders and appends to the decision log (including vetoes). A dry run appends nothing and submits nothing.
- `reconcile_outcomes.py` — **read-only against the broker**. Matches exact recorded submitted actions to order history, preferring an explicit order ID and otherwise requiring unique ticker/side/quantity/limit evidence. It appends newly observed order states to `broker_outcomes.jsonl` with deterministic evidence keys. It never rewrites decisions, treats approvals as fills, or submits orders.

Cadence (manual locally while hosted schedules remain authentication-blocked):

1. **Pre-Market / Market Open** (e.g. 09:00–09:25 ET, Mon–Fri):
   - `trading_job.py --mode premarket`; `exit_monitor.py` for existing positions.
   - Review stale unfilled limit orders from prior sessions; no project script automatically cancels them.
   - Researcher: run §2 scan. Executor: Regime Router (§3) → Microstructure Filter (§4) → Scorecard (§5). Risk Auditor: approve/veto (§7). Write a ticket; human reviews the dry run and only then runs `--execute CODE`.
2. **Mid-Session Check** (every 2–4 hours during market hours):
   - `trading_job.py --mode intraday`; `exit_monitor.py` — execute its SELL ticket when a stop/target/time-stop fired; breakeven and trailing-stop moves are state updates, not orders.
   - Enforce the daily drawdown circuit breaker if triggered.
3. **End-of-Day Reflection** (once daily after 16:00 ET; before 16:00 the job dates the report to the prior session):
   - `trading_job.py --mode postclose` appends the equity point and posts the drawdown report.
   - Post the daily summary to the Slack channel (§11), if configured.

---

## 9. Decision Log (scored artifact)

Append **one JSON object per line — including rejected decisions — to `dashboard/data/decision_log.jsonl`.** Judges ask "what failed and why"; a rejection log answers that better than a slide, and it's also what feeds the dashboard's decision-log table. Schema and field notes: `dashboard/data/decision_log_schema.md`. (JSONL, not the pipe-delimited sketch this section used to show — `thesis_summary` is free text and will contain commas, which breaks naive delimited parsing.)

Broker outcomes are independent, append-only evidence in `dashboard/data/broker_outcomes.jsonl`, not edits to the original decision. The dashboard joins on decision timestamp plus ticker to avoid collisions within batched reviews. All three historical submitted entries currently have broker order/fill evidence; human-approval events and ticket-hash chains are not independently retained and are not inferred from the fill.

---

## 10. Dashboard & Reporting (part of the judging rubric, not optional polish)

- **Already scaffolded**: `dashboard/` in this project — positions, open orders, P&L, equity curve, drawdown, and a filterable decision-log table, reading the static files in `dashboard/data/`. Run `python3 -m http.server 8787 --directory dashboard` from the project root (see `dashboard/README.md` for the full data contract). It renders correctly with empty placeholder data out of the box.
- **Keep it fed**: each local `trading_job.py` run overwrites `data/account.json`, `data/positions.json`, and `data/open_orders.json` in place. Post-close mode adds or replaces that session's point in `data/equity_curve.json`; confirmed `place_orders.py` runs append decisions and vetoes to `data/decision_log.jsonl` (§9), while dry runs do not. `reconcile_outcomes.py` appends independently observed order/fill states to `data/broker_outcomes.jsonl`. Update `data/config.json`'s `starting_equity` and `account_label` to the real competition account before relying on the snapshots.
- **Cloud status**: the read-only Coordinator / Researcher / Risk Auditor workflow has a recorded fixture validation, but no cloud Executor exists and execution remains local and confirmation-gated. Existing hosted schedules are still on the legacy agent and authentication-blocked; no migration or authenticated scheduled operation is claimed. QCA reports are separate artifacts and do not update this static dashboard. Never put access tokens, OAuth callbacks, or credential contents in client-side JavaScript or repository files.
- **Offline check**: run `python3 scripts/fixture_demo.py` from the project root to exercise bundled BUY/SELL tickets against the production validation and rule functions. It prints `FIXTURE ONLY` and `orders_submitted=0`, uses no credentials or network, and does not write dashboard data.
- **Submission path**: `SUBMISSION.md` contains the reviewer narrative, evidence matrix, five-minute demo, current verification results, and known limitations. Final desktop/mobile captures are indexed in `dashboard/evidence/manifest.json`.

---

## 11. Slack Channel (counts toward the "automation" half of the usage score)

Optional future integration, not a live claim: per handbook §5, create a Slack app (Bot token `xoxb-`, App token `xapp-`) and connect it in Qoder's Create Bot dialog under the template's Channels tab. Only after scheduled authentication and read-only validation are complete should runs post the pre-market scan, risk alerts, and EOD trade-log summary. Keep both tokens private — enter them only in the token fields, never in prompts, source, dashboards, or unmasked screenshots.

---

## 12. Version Control & Agent Hygiene

- Keep a local copy of the working agent configuration in `AGENTS.md`: system prompt, model, tool permissions, MCP connections, skill bindings, and sub-agent versions, with a timestamped comment block (retrieval time in UTC, agent ID, cloud version, local revision, change summary) per agent.
- Save the working configuration before every change; after updating, retrieve it again and confirm only the intended changes applied.
- Never include PATs, OAuth tokens, or other credentials in `AGENTS.md` or anywhere in the repo.
