# TODO

Status: Friday 2026-11-27, ~10:40 ET / ~23:40 SGT. The final half-day session closes 13:00 ET (02:00 SGT Saturday). Local account figures below were last verified 2026-11-26 and have not been re-read today.

## Engineering improvement backlog

See [IMPROVEMENT_TRACKER.md](IMPROVEMENT_TRACKER.md) for ticket-level verification. Completed: **EXE-001** fill-aware exits, **TIME-001** real trading calendar, **UI-001** freshness/risk dashboard, **UI-002** available broker-linked audit outcomes, **STRAT-001** deterministic scenarios, **REUSE-001** offline demo/docs, and **UI-003** responsive screenshots. Remaining: **DATA-001** COST provider-data reconciliation and **QCA-001** deployment authentication, now blocked by token portability rather than a missing upload. **QCA-002** real-data validation ran fail-closed; schedule migration stays deferred.

## Current book and next action

- [x] Approve and submit the book in `dashboard/data/tickets/2026-11-24.json`. Filled: AAPL 57 @ 346.50 (order 3303855), COST 18 with broker-reported average entry 954.08 despite the 1058.00 limit (3303856), TSLA 21 @ 376.50 (3303857). The COST discrepancy is unexplained; do not infer a cause.
- [x] Verify fills and initialise `dashboard/data/trade_state.json` with `python3 scripts/exit_monitor.py`.
- [x] Reconcile COST's stale scale-out flag against actual holdings. The broker still holds all 18 shares and state is now `scaled_out: false`; proposals and approvals are not treated as fills.
- [ ] Review the latest 14:10 ET proposal in `dashboard/data/tickets/2026-11-25-exits.json`: **COST SELL 9 @ 1085.60 limit** (50% scale-out). It was not submitted and cannot execute during Thanksgiving because orders are RTH-only. TSLA recovered above EMA10 and is back on hold; the earlier two-order ticket and confirmation code are obsolete. Re-run the read-only monitor before Friday's session, then use a fresh dry run and exact-order confirmation gate.
- [ ] Reconcile the COST fill-price anomaly against authoritative provider deal/cash records; keep actual broker entry 954.08 in exit state. The $30 ex-dividend adjustment does not explain the $103.92 limit-to-fill difference.

## Safety and local validation

- [x] Exit path: `scripts/exit_monitor.py` covers stop, target, breakeven +1.5 ATR, fill-aware 50% scale-out +2.0 ATR, 1.5 ATR trail, completed-session time-stop, and 10 EMA break. Open SELLs suppress duplicate proposals. `place_orders.py` executes validated SELLs with the same dry-run + confirmation-code gate as BUYs.
- [x] Real US session calendar: Thanksgiving is excluded and the Friday half day counts. Time-stops use completed sessions; the current session can trigger the EMA rule. Missing calendar data fails closed.
- [x] Structural ticket/config validation runs before account or CLI access. The fixture demo is credential-free and writes nothing: `python3 scripts/fixture_demo.py`.
- [x] **91 offline tests pass**: `python3 -m unittest discover -s tests`. Coverage includes entry/portfolio/exit rules, partial fills, calendar behavior, malformed inputs, fixture isolation, deterministic gap/holiday/circuit-breaker scenarios, and append-only broker-evidence reconciliation.
- [x] Broker outcome tracing: `python3 scripts/reconcile_outcomes.py` linked all three recorded submitted entries to the correct broker orders and fills. A repeated run appended zero duplicates and changed no decisions. Unavailable human-approval evidence remains explicitly unclaimed.
- [x] Dashboard browser QA: freshness, exposure, monitored-stop risk, stops/targets/ratings, filters, rationale and broker-evidence expansion, print controls, responsive scrolling, and no console errors. Final desktop/mobile captures show 17 decisions and three broker-linked fills; captions and source timestamps are in `dashboard/evidence/`.

## Automation

- [ ] Optional local launchd scheduling for dashboard refresh. The Mac must be awake. Manual local runs remain the verified path while hosted authentication is blocked.
- [x] Cloud schedules created 2026-11-24 on hosted env `env_00we8uct1883lt90kt2l`, legacy agent v4, cron in America/New_York: premarket `dep_00wgm6mk62fb5qi5xz00`, intraday `dep_00wgm6nmt2fia5ddqzs5`, post-close `dep_00wgm6o54bjltah1eoub`. They have not been migrated to the coordinator and are not authenticated scheduled automation to rely on.
- [ ] Cloud auth is blocked by credential portability, not upload. Both files were uploaded (`file_00wrtk12518ua4ujk189`, `file_00wrtk39fcg74yhpwphh`) and mounted in `sess_00wrtpgz5c741lahopz9` on 2026-11-27. The CLI could not decrypt `token.json`: it is encrypted against the macOS Keychain key and the Linux sandbox has no `org.freedesktop.secrets`. `config.json` also pins `token_file` to `/Users/erickchandra/.moomoo/token.json`. Re-uploading the same file cannot fix this. A working headless path needs a credential that decrypts in a fresh Linux sandbox, and OAuth callbacks must stay out of chat and artifacts.
- [x] Hosted sandbox probe passed for Linux, CLI installation, API base, and network; only deployment authentication is missing. Historical interactive authentication does not persist into fresh deployment runs.
- [x] Real-data workflow attempted read-only on 2026-11-27 in `sess_00wrtpgz5c741lahopz9`. Both delegations are proven (Researcher `sthr_00wrtquxe8f0gutyjfu3` → Risk Auditor `sthr_00wrtvdv2d05ce8s04mz`). Auth failed, the auditor returned `vetoed` / NO ACTION on all ten names, `orders_submitted=0`, and artifact `file_00wru4jyds2dc4hcoo3h` was delivered. No schedule was migrated.

## Docs and submission

- [x] Strategy and dashboard docs describe the actual CLI, ticket, confirmation-code, static-dashboard, and cloud-authentication boundaries.
- [x] Real QCA multi-agent resources exist: Coordinator `agent_00whqoqtqjbpcddgqmaf`, Researcher `agent_00whqnb40obggozqe5kb`, Risk Auditor `agent_00whqncq5b2tcyeat7pp`. Fixture validation session `sess_00whqperc0b28c1o2p6p` passed with `orders_submitted=0`; no cloud Executor exists.
- [x] `AGENTS.md` records verified configuration, commands, resource IDs, hashes, and safety boundaries without credentials.
- [x] Screen-capture the dashboard with real positions and broker-linked outcomes. Source timestamps, captions, and visual-verification notes are recorded in `dashboard/evidence/manifest.json`.
- [x] UI-002 is complete for available evidence: broker order IDs/fills are append-only and linked by decision timestamp plus ticker. Independent human-approval events and ticket-hash chains are unavailable and are not claimed.
- [x] Final narrative and a five-minute demo path are in `SUBMISSION.md`, with fixture, real-account, and cloud-validation evidence clearly separated.
- [x] Complete QCA authentication personally, then perform the real-data multi-agent run and one validated schedule migration. Actual competition submission is not verified by this repository. Update 2026-11-27: the upload and real-data run happened, but the token could not decrypt in Linux; the run failed closed with zero orders and no migration.

## Decisions before the final session

- [ ] Approve, change, or reject the current COST-only SELL proposal after refreshing it; no order is placed by this engineering work.
- [ ] Decide whether to hold through Thursday's closure and holiday headline risk.
- [ ] Decide the Friday 13:00 ET closing stance. No fresh entry without new research passing every gate and the usual human confirmation.
