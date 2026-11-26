# Improvement Tracker

Engineering backlog for the Moomoo x Qoder AI Trading Agent Challenge. `TODO.md` tracks immediate account and operator decisions; this file owns implementation improvements.

Status values: **Proposed**, **In Progress**, **Blocked**, **Done**. Close a ticket only with recorded verification evidence. Trading-rule changes require offline tests, dashboard changes require browser QA, and order placement always remains outside ticket validation unless separately approved by the user.

## Priority queue

| ID | Priority | Status | Improvement | Primary scoring area |
| --- | --- | --- | --- | --- |
| EXE-001 | P0 | Done | Make exit state fill-aware | Strategy and risk |
| DATA-001 | P0 | In Progress | Reconcile the COST fill-price anomaly | Strategy and risk |
| TIME-001 | P0 | Done | Use a real US trading calendar | Strategy and risk |
| QCA-001 | P0 | Blocked | Authenticate fresh deployment runs | Qoder usage |
| QCA-002 | P1 | Blocked | Validate and migrate the real multi-agent workflow | Qoder usage |
| UI-001 | P1 | Done | Add freshness and portfolio-risk visibility | Strategy and risk |
| UI-002 | P1 | Done | Build the audit and submission-evidence view | Qoder usage |
| STRAT-001 | P1 | Done | Add deterministic scenario and stress replay | Strategy and risk |
| REUSE-001 | P1 | Done | Package a reproducible, credential-free demo | Reusability |
| UI-003 | P2 | Done | Polish and capture the final dashboard | Presentation |

P0 protects correctness or unblocks automation. P1 improves judging evidence and reusability. P2 is final presentation polish.

## Tickets

### EXE-001 — Make exit state fill-aware

**Priority:** P0 · **Status:** Done · **Depends on:** None

**Problem:** `exit_monitor.py` marked a scale-out as applied when it proposed the SELL, even if no order was submitted or filled. COST demonstrated this mismatch: the broker held 18 shares while state recorded `scaled_out: true`.

**Scope:**
- Distinguish proposed, open, partially filled, and quantity-confirmed scale-outs.
- Update quantity, scale-out, and stop state from actual broker holdings rather than user approval alone.
- Make repeated monitor runs idempotent and prevent duplicate proposals while a SELL is open.
- Broker-linked decision outcomes remain in UI-002; no decision history is rewritten.

**Acceptance criteria:**
- [x] An unsubmitted or unfilled scale-out never sets `scaled_out: true`.
- [x] Partial fills update only the filled quantity and leave the remainder managed correctly.
- [x] Repeating a monitor run with unchanged broker state does not duplicate tickets or log rows.
- [x] Existing COST state is reconciled against actual broker holdings before the next scale-out is trusted.
- [x] Offline tests cover unfilled, submitted-unfilled, partial, full, cancelled, and repeated-run cases.
- [x] `python3 -m unittest discover -s tests` passes.

**Verification — 2026-11-25:** Live reconciliation reset COST to `scaled_out: false` while all 18 shares remained held. The 13:43 ET read-only run proposed COST SELL 9 without marking it filled. Full suite: 85 tests passed.

### DATA-001 — Reconcile the COST fill-price anomaly

**Priority:** P0 · **Status:** In Progress · **Depends on:** None

**Problem:** COST order 3303856 had a 1058.00 limit, while broker order/position data reports an average entry of 954.08. The cause is unknown.

**Verified evidence — 2026-11-25:**
- The original ticket specifies BUY 18 at a 1058.00 limit with a 30.00 ex-dividend adjustment.
- Read-only CLI order history reports order 3303856 as filled, quantity 18, limit 1058.00, average fill 954.08, created 2026-11-24T06:45:57-05:00 and updated 2026-11-24T12:18:03-05:00.
- The three known fills total 44,830.44 at the broker-reported averages. Starting equity 100,000.00 less that notional and current cash 55,166.59 leaves 2.97, matching the derived residual/fees. Current funds therefore support the economic effect of the 954.08 COST entry.
- The limit-to-fill difference is 103.92; the documented 30.00 adjustment does not reconcile it.
- The CLI exposes order history but no separate fill/deal or cash-log command. Read-only MCP order-fee and cash-log probes for account 5829931/order 3303856 were also attempted and both returned HTTP 403, so they supplied no additional records. No cause has been established and no state correction beyond using the broker-reported entry is justified. Provider follow-up requires authoritative deal and cash-ledger records for this order.

**Scope:**
- Compare the original ticket, order record, available fill/deal records, funds movements, and any supported corporate-action or ex-dividend evidence.
- Record the source and timestamp of every relevant value without exposing credentials.
- Keep the actual broker entry in exit calculations unless authoritative evidence establishes a correction.

**Acceptance criteria:**
- [x] A factual reconciliation is recorded, or the remaining unknown fields and provider escalation are documented.
- [x] No unsupported cause is inferred.
- [ ] Any state correction is backed by broker evidence and covered by a regression test.
- [x] Dashboard and reports distinguish the submitted limit from the broker-reported entry.

### TIME-001 — Use a real US trading calendar

**Priority:** P0 · **Status:** Done · **Depends on:** None

**Problem:** The time-stop currently counts weekdays, which treats market holidays as trading days.

**Scope:**
- Source valid US trading sessions through the existing market-data path, with an injectable offline fixture for tests.
- Define session-date behavior for premarket, intraday, post-close, weekends, holidays, and half days.
- Keep scheduling and exit evaluation consistent with the same calendar.

**Acceptance criteria:**
- [x] Thanksgiving 2026 and the Friday half day produce the intended session counts.
- [x] Time-stops use completed trading sessions rather than elapsed weekdays.
- [x] Missing calendar data fails closed without inventing a session count.
- [x] Offline tests cover weekends, full holidays, half days, and repeated runs.

**Verification — 2026-11-25:** `moomoo trading-days` returned Nov 20, 23, 24, 25 and the Nov 27 morning session, excluded Thanksgiving, and included Nov 30. Live exits and offline fixtures use the same session-count functions; 85 tests passed.

### QCA-001 — Authenticate fresh deployment runs

**Priority:** P0 · **Status:** Blocked · **Owner:** User for credential upload; agent for configuration validation · **Depends on:** User upload through the QCA UI

**Problem:** Hosted deployment runs start with fresh filesystems and currently lack moomoo authentication.

**Scope:**
- User personally uploads `token.json` and `config.json` through the QCA UI.
- Mount both files into the applicable deployments and bootstrap them to `/root/.moomoo/` with mode 600.
- Run one authenticated, read-only validation in a fresh deployment context.

**Acceptance criteria:**
- [ ] A fresh deployment resolves the intended API base and authenticated competition account.
- [ ] Read-only account and quote calls succeed without interactive OAuth.
- [ ] Missing or expired authentication stops the run without fallback to another account.
- [ ] No token, callback URL, or credential content appears in chat, logs, artifacts, dashboard data, or Markdown.

**Inspection — 2026-11-26:** The three existing deployments still have `resources=[]`; recent artifacts through 18:00:28Z report authentication failure. No `token.json` or `config.json` file resources were visible. No authenticated real-data coordinator session was created and no schedule was changed.

### QCA-002 — Validate and migrate the real multi-agent workflow

**Priority:** P1 · **Status:** Blocked · **Depends on:** QCA-001

**Scope:**
- Run Coordinator `agent_00whqoqtqjbpcddgqmaf` with Researcher `agent_00whqnb40obggozqe5kb` and Risk Auditor `agent_00whqncq5b2tcyeat7pp` on a real read-only account packet.
- Validate structured outputs, independent rule arithmetic, delegation order, and failure behavior.
- Capture session and artifact evidence, then migrate schedules only after validation.
- Preserve the local confirmation-gated execution path and existing schedules until each migration is verified.

**Acceptance criteria:**
- [ ] A real-data run proves both delegations and final reconciliation.
- [ ] Missing authentication, malformed output, or failed delegation fails closed.
- [ ] The run submits zero orders and returns `human_action_required=true`.
- [ ] One schedule is migrated and observed successfully before any broader migration.
- [ ] Legacy configuration remains available until the replacement is verified.
- [ ] `AGENTS.md` is updated from retrieved configuration after migration.

### UI-001 — Add freshness and portfolio-risk visibility

**Priority:** P1 · **Status:** Done · **Depends on:** None

**Scope:**
- Show the last successful refresh and a prominent stale-data state.
- Display cash/invested percentages, per-position dollar risk, and distance to stop and target.
- Surface the circuit breaker, daily order count, and active rule findings near the account summary.
- Distinguish monitored stops from resting broker orders.

**Acceptance criteria:**
- [x] Stale or malformed data is visible rather than silently rendered as current.
- [x] Risk values reconcile with the JSON snapshots and exit state.
- [x] Empty, partial, and populated datasets render without misleading values.
- [x] Desktop and narrow-screen browser QA passes with no console errors.

**Verification — 2026-11-25:** Headless Chrome passed populated, stale, future, malformed, empty, and partial-data checks at 1280×900 and 375×812 with no console errors. Main-agent browser QA against the 13:38 ET snapshot confirmed three positions, $1,822.21 remaining stop risk, cash/invested exposure, both charts, and no page overflow or console warnings/errors.

### UI-002 — Build the audit and submission-evidence view

**Priority:** P1 · **Status:** Done for available broker evidence · **Depends on:** EXE-001 for fill/outcome accuracy

**Scope:**
- Present Researcher, Risk Auditor, recorded action, and independently observed broker result as separate stages.
- Link research evidence, veto reasons, order IDs, fills, and follow-up outcomes where available; identify missing human-approval artifacts instead of inferring them.
- Produce a static, submission-ready report using non-sensitive data.
- Clearly separate fixture validation from authenticated real-data validation.

**Acceptance criteria:**
- [x] A reviewer can trace all three recorded submitted entries to their broker order and fill; vetoed/no-action rows remain explicitly non-submitted.
- [x] Vetoes and no-action decisions remain visible.
- [x] Dry runs are not represented as submitted orders.
- [x] No credentials or sensitive callback data are included.
- [x] Browser QA verifies expanded details, filtering, empty states, and correct ticker-specific evidence joins.

**Verification — 2026-11-26:** `scripts/reconcile_outcomes.py` appended three order-history events on its first run and zero on an identical second run; all three recorded submitted decisions matched and original decisions were unchanged. AAPL, COST, and TSLA map only to orders 3303855, 3303856, and 3303857 respectively. Six new offline tests cover linkage, ambiguity, explicit IDs, state changes, idempotency, and exclusion of vetoes/errors/dry runs; the full suite passes 91 tests. Browser QA verified 17 decisions, three broker rows, filters and empty states, expanded evidence, no console errors/warnings, and no document overflow. Final desktop/mobile PNGs were visually inspected and are indexed in `dashboard/evidence/manifest.json`.

**Remaining evidence boundary:** The dashboard does not possess an independent human-approval event or ticket-hash chain, so auditor approval plus a recorded submission is not represented as cryptographic proof of user approval. Broker history verifies order and fill fields only. The COST limit/average-fill discrepancy remains open under DATA-001.

### STRAT-001 — Add deterministic scenario and stress replay

**Priority:** P1 · **Status:** Done · **Depends on:** TIME-001; EXE-001 for exit scenarios

**Scope:**
- Replay fixed market/account fixtures through the same entry, portfolio, and exit functions used locally.
- Include gap-through-stop, target gap, partial fill, holiday, correlated-loss, circuit-breaker, and stale-data scenarios.
- Report rule behavior and risk outcomes without optimizing thresholds to fit the current competition window.

**Acceptance criteria:**
- [x] Replay uses production rule functions rather than a separate reimplementation.
- [x] Results are deterministic and require no CLI, network, account, or broker access.
- [x] Every scenario states its expected action and verifies it in offline tests.
- [x] Any proposed rule change is documented separately for user review rather than silently introduced.

**Verification — 2026-11-25:** `tests/test_scenarios.py` covers gap-through-stop, target gap, partial scale-out fill, Thanksgiving, correlated loss with the circuit breaker and halved risk budget, and unavailable snapshot data. It calls the production `trading_job`, `place_orders`, and `exit_monitor` functions directly. No thresholds changed; full suite: 85 tests passed.

### REUSE-001 — Package a reproducible, credential-free demo

**Priority:** P1 · **Status:** Done · **Depends on:** None

**Scope:**
- Provide a one-command fixture demo that exercises research input, rule evaluation, dashboard data, and tests without credentials.
- Validate configuration and ticket schemas at system boundaries.
- Correct stale strategy documentation to describe the CLI, ticket file, confirmation code, actual QCA state, and static dashboard.
- Keep account, basket, risk limits, schedules, and environment-specific values clearly separated from reusable logic.

**Acceptance criteria:**
- [x] A new user can run the fixture demo and tests using documented commands.
- [x] Invalid configuration or tickets fail with actionable errors before any broker call.
- [x] Documentation matches retrieved code and cloud configuration.
- [x] No real credential or token is required or included in fixture data.
- [x] `AGENTS.md`, `TODO.md`, and this tracker are updated when behavior changes.

**Verification — 2026-11-25:** `python3 scripts/fixture_demo.py` passed valid BUY/SELL fixtures and printed `FIXTURE ONLY` plus `orders_submitted=0`. Tests prove no CLI, subprocess, network, account, broker, logging, or dashboard writes. Structural ticket/config failures abort before account verification or CLI access; 85 tests passed.

### UI-003 — Polish and capture the final dashboard

**Priority:** P2 · **Status:** Done · **Depends on:** UI-001 and UI-002

**Scope:**
- Improve spacing, responsive tables, readable number formatting, and visual hierarchy after the evidence views are correct.
- Capture final screenshots with real paper-account positions and a separate fixture-safe presentation set if needed.
- Prepare concise submission captions explaining the actual Qoder workflow and human gate.

**Acceptance criteria:**
- [x] Final views are browser-tested at desktop and narrow widths.
- [x] Screenshots contain no secrets and do not imply unsubmitted orders were executed.
- [x] Captions distinguish current results, historical decisions, and fixture demonstrations.
- [x] Screenshot files and their source timestamps are recorded for submission.

**Verification — 2026-11-25 and 2026-11-26:** Desktop and mobile PNGs, captions, and source account timestamps are preserved in `dashboard/evidence/`. The final 2026-11-26 captures contain 17 decisions and three correctly linked broker fills, with no loading warnings or page overflow. All four images were visually inspected. They show real paper-account snapshots and separate recorded outcomes from broker evidence; the screenshots themselves are not proof of human approval or order submission.

## Delivery discipline

- Complete EXE-001 before trusting another COST scale-out proposal.
- Keep cloud migration separate from dashboard work so failures remain isolated.
- Prefer verified evidence over new indicators, additional tickers, or extra trading activity.
- Do not add autonomous entries, live trading, or another paper account.
- Record completion evidence in the relevant ticket and update its status only after verification.
