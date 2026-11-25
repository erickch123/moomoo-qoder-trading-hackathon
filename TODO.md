# TODO

Status: Wednesday 2026-11-25, 13:43 ET / 02:43 SGT Thu; US market open. Competition paper account 5829931's 13:38 ET snapshot has net assets $102,966.63 (+2.97% from $100,000 start), cash $55,166.59 and unrealized P&L +$2,972.28. It holds AAPL 57, COST 18 and TSLA 21, with no open orders and no rule breaches. Window closes Sat 2026-11-28; Thu 26 Nov closed (Thanksgiving), Fri 27 Nov half day (closes 13:00 ET = 02:00 SGT Sat).

## Engineering improvement backlog

See [IMPROVEMENT_TRACKER.md](IMPROVEMENT_TRACKER.md) for ticket-level verification. Completed: **EXE-001** fill-aware exits, **TIME-001** real trading calendar, **UI-001** freshness/risk dashboard, **STRAT-001** deterministic scenarios, **REUSE-001** offline demo/docs, and **UI-003** responsive screenshots. Remaining: **DATA-001** COST provider-data reconciliation, **UI-002** broker-linked audit outcomes, **QCA-001** deployment authentication (blocked on user credential upload), then **QCA-002** real-data validation and schedule migration.

## Current book and next action

- [x] Approve and submit the book in `dashboard/data/tickets/2026-11-24.json`. Filled: AAPL 57 @ 346.50 (order 3303855), COST 18 with broker-reported average entry 954.08 despite the 1058.00 limit (3303856), TSLA 21 @ 376.50 (3303857). The COST discrepancy is unexplained; do not infer a cause.
- [x] Verify fills and initialise `dashboard/data/trade_state.json` with `python3 scripts/exit_monitor.py`.
- [x] Reconcile COST's stale scale-out flag against actual holdings. The broker still holds all 18 shares and state is now `scaled_out: false`; proposals and approvals are not treated as fills.
- [ ] Review the latest 13:43 ET proposals in `dashboard/data/tickets/2026-11-25-exits.json`: **COST SELL 9 @ 1087.17 limit** (50% scale-out; last 1092.63) and **TSLA SELL 21 @ 376.27 limit** (10 EMA break; last 378.16 below EMA10 378.47). Neither has been submitted. A non-submitting dry run approved both orders; no decision-log rows were added and the confirmation code was not used or recorded. Re-run the read-only monitor before review if prices may have moved, then use the normal dry run and exact-order confirmation gate.
- [ ] Reconcile the COST fill-price anomaly against authoritative provider deal/cash records; keep actual broker entry 954.08 in exit state. The $30 ex-dividend adjustment does not explain the $103.92 limit-to-fill difference.

## Safety and local validation

- [x] Exit path: `scripts/exit_monitor.py` covers stop, target, breakeven +1.5 ATR, fill-aware 50% scale-out +2.0 ATR, 1.5 ATR trail, completed-session time-stop, and 10 EMA break. Open SELLs suppress duplicate proposals. `place_orders.py` executes validated SELLs with the same dry-run + confirmation-code gate as BUYs.
- [x] Real US session calendar: Thanksgiving is excluded and the Friday half day counts. Time-stops use completed sessions; the current session can trigger the EMA rule. Missing calendar data fails closed.
- [x] Structural ticket/config validation runs before account or CLI access. The fixture demo is credential-free and writes nothing: `python3 scripts/fixture_demo.py`.
- [x] **85 offline tests pass**: `python3 -m unittest discover -s tests`. Coverage includes entry/portfolio/exit rules, partial fills, calendar behavior, malformed inputs, fixture isolation, and deterministic gap/holiday/circuit-breaker scenarios.
- [x] Dashboard browser QA: freshness, exposure, monitored-stop risk, stops/targets/ratings, filters, rationale expansion, print controls, responsive scrolling, and no console errors. Desktop/mobile captures and captions are in `dashboard/evidence/`.

## Automation

- [ ] Optional local launchd scheduling for dashboard refresh. The Mac must be awake. Manual local runs remain the verified path while hosted authentication is blocked.
- [x] Cloud schedules created 2026-11-24 on hosted env `env_00we8uct1883lt90kt2l`, legacy agent v4, cron in America/New_York: premarket `dep_00wgm6mk62fb5qi5xz00`, intraday `dep_00wgm6nmt2fia5ddqzs5`, post-close `dep_00wgm6o54bjltah1eoub`. They have not been migrated to the coordinator and are not authenticated scheduled automation to rely on.
- [ ] Cloud auth remains blocked on user action: upload `~/.moomoo/token.json` and `~/.moomoo/config.json` through the QCA UI, mount both in the applicable deployments, and bootstrap them to `/root/.moomoo/` with mode 600. Then run one authenticated read-only validation in a fresh deployment. Keep both files and callback URLs out of chat and artifacts.
- [x] Hosted sandbox probe passed for Linux, CLI installation, API base, and network; only deployment authentication is missing. Historical interactive authentication does not persist into fresh deployment runs.
- [ ] After QCA-001, run the real Coordinator → Researcher → Risk Auditor workflow on authenticated read-only data, verify both delegations and zero orders, and migrate one schedule only after validation.

## Docs and submission

- [x] Strategy and dashboard docs describe the actual CLI, ticket, confirmation-code, static-dashboard, and cloud-authentication boundaries.
- [x] Real QCA multi-agent resources exist: Coordinator `agent_00whqoqtqjbpcddgqmaf`, Researcher `agent_00whqnb40obggozqe5kb`, Risk Auditor `agent_00whqncq5b2tcyeat7pp`. Fixture validation session `sess_00whqperc0b28c1o2p6p` passed with `orders_submitted=0`; no cloud Executor exists.
- [x] `AGENTS.md` records verified configuration, commands, resource IDs, hashes, and safety boundaries without credentials.
- [x] Screen-capture the dashboard with real positions. Source timestamps and captions are recorded in `dashboard/evidence/manifest.json`.
- [ ] UI-002 remains partial: add broker order IDs/fill evidence and append-only outcome follow-ups before claiming independent proposal-to-fill traceability. Do not fabricate unavailable ticket, approval, broker, or QCA evidence.

## Decisions before the final session

- [ ] Approve, change, or reject the current COST/TSLA SELL proposals; no order is placed by this engineering work.
- [ ] Decide whether to hold through Thursday's closure and holiday headline risk.
- [ ] Decide the Friday 13:00 ET closing stance. No fresh entry without new research passing every gate and the usual human confirmation.
