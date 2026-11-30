# TODO

Status: Monday 2026-11-30. The competition trading window closed on 2026-11-27 at 13:00 ET; no further orders are possible or proposed. Final read-only post-close evidence was frozen on 2026-11-29 for the 2026-11-27 session: net assets **$103,763.95**, cash **$55,166.59**, invested **$48,597.36**, unrealized P&L **$3,766.92**. Submission is due today, 2026-11-30; the package and deck are built, and the remaining action is the Luma upload.

## Engineering improvement backlog

See [IMPROVEMENT_TRACKER.md](IMPROVEMENT_TRACKER.md) for ticket-level verification. Completed: **EXE-001** fill-aware exits, **TIME-001** real trading calendar, **UI-001** freshness/risk dashboard, **UI-002** available broker-linked audit outcomes, **STRAT-001** deterministic scenarios, **REUSE-001** offline demo/docs, and **UI-003** responsive screenshots. Remaining: **DATA-001** COST provider-data reconciliation and **QCA-001** deployment authentication, now blocked by token portability rather than a missing upload. **QCA-002** real-data validation ran fail-closed; schedule migration stays deferred.

## Current book and next action

- [x] Approve and submit the book in `dashboard/data/tickets/2026-11-24.json`. Filled: AAPL 57 @ 346.50 (order 3303855), COST 18 with broker-reported average entry 954.08 despite the 1058.00 limit (3303856), TSLA 21 @ 376.50 (3303857). The COST discrepancy is unexplained; do not infer a cause.
- [x] Verify fills and initialise `dashboard/data/trade_state.json` with `python3 scripts/exit_monitor.py`.
- [x] Reconcile COST's stale scale-out flag against actual holdings. The broker still holds all 18 shares and state is now `scaled_out: false`; proposals and approvals are not treated as fills.
- [x] The 2026-11-25 COST SELL 9 @ 1085.60 scale-out proposal in `dashboard/data/tickets/2026-11-25-exits.json` was never submitted and expired with the trading window. No SELL was placed; all three positions remain open in the final snapshot. The fill-aware exit monitor was not rerun after the close because the broker order-list endpoint now returns a backend error and no exit could execute anyway.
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
- [ ] Cloud auth is blocked by credential portability, not upload. Both files were uploaded (`file_00wrtk12518ua4ujk189`, `file_00wrtk39fcg74yhpwphh`) and mounted in `sess_00wrtpgz5c741lahopz9` on 2026-11-27. The CLI could not decrypt `token.json`: it is encrypted against the macOS Keychain key and the Linux sandbox has no `org.freedesktop.secrets`. `config.json` also pins `token_file` to `~/.moomoo/token.json`. Re-uploading the same file cannot fix this. A working headless path needs a credential that decrypts in a fresh Linux sandbox, and OAuth callbacks must stay out of chat and artifacts.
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
- [x] Root `README.md` gives a credential-free quickstart (91 tests, fixture demo, dashboard), expected outputs, the credentialed live path, and explicit fixture/real/cloud claim boundaries.
- [x] Submission deck `submission/Moomoo_Qoder_Submission.pptx` is a 10-slide, 16:9 deck covering architecture, gates, risk limits, the three broker-linked fills, failures, final paper result, Qoder usage, reuse, and limitations.
- [x] `scripts/package_submission.py` builds `submission/moomoo-qoder-trading-agent.zip` deterministically, excluding git metadata, caches, credentials, env files, the Qoder site descriptor, preview artifacts, and the generated `deck-site/`. The archive includes the deck, README, scripts, tests, dashboards, and skill ZIPs.
- [x] Deck published to Qoder cloud as a public Qoder Site (2026-11-30): https://moomoo-qoder-submission-deck-j78mz7mc1kl.qoder.website, project `01a22d0c-096c-7e58-a383-452a71b91bb3`. Slides are pixel renders of the saved `.pptx`; source in `deck-site/`. Side effect: the draft rewrote the local `.Paper Trading Agent Dashboard.qoder.site` descriptor to point at the deck project — the dashboard's live site (`01a221c2-862e-78be-8072-85335f861ac5`) is unchanged, but its local binding must be restored with a `prepare_site` using the dashboard `projectId` before future dashboard republishes.
- [x] Deck revised 2026-11-30 on user instruction: slide 5 keeps only desk-level failures (14 vetoes, COST gap, post-close endpoint); the zero-cloud-order, missing-auth, malformed-output, and failed-delegation items were removed from slides 1 and 5, and the cover stat, Qoder-usage, and boundary claims were reframed around read-only orchestration. Slides re-rendered at 1920x1080 from the saved `.pptx` and the deck site republished to the same URL. Public ZIP rebuilt (sha256 `4e2ea86d…`); private ZIP rebuilt (sha256 `4ff1f54a…`).
- [ ] Restore the dashboard descriptor binding (post-submission): prepare `public-dashboard/` with the dashboard `projectId` so the directory's descriptor points back to the dashboard site.

## Final session outcome

- [x] No further orders were placed in the final 2026-11-27 half-day session. The book finished with AAPL 57, COST 18, TSLA 21 and 53.17% cash.
- [x] Final evidence freeze on 2026-11-29: `trading_job.py --mode postclose --skip-orders` wrote the 2026-11-27 closing snapshot and final equity point; broker reconciliation appended 0 new events (3 recorded, 0 unmatched); 91 offline tests and the fixture demo passed again; final desktop/mobile captures were visually inspected and indexed in `dashboard/evidence/manifest.json`.
- [ ] Remaining before the 2026-11-30 submission: commit and push manually, decide whether the private redacted Qoder Site becomes public, optionally delete the two uploaded QCA credential file objects, and keep the COST anomaly and fail-closed cloud status worded exactly as documented.
