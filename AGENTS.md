# AGENTS.md

## Scope

This project runs the Moomoo x Qoder AI Trading Agent Challenge on competition paper account `5829931`, US market (`market_id: 100`). It combines a local, human-gated execution path, a static dashboard, offline rule tests, and Qoder Cloud Agents (QCA).

Cloud configuration was retrieved at **2026-11-24T19:46:22Z** and deployment authentication was reinspected on **2026-11-26**. Local implementation, 91 offline tests, the fixture demo, broker reconciliation, and browser QA were verified at **2026-11-26T19:52:34Z**. This is a Git repository; local script versions below are SHA-256 prefixes for the recorded verification state.

## Safety boundaries

- Use only simulated account `5829931`, whose CLI `account_type` must be `2`. Never substitute another paper account and never use live order commands.
- Orders use regular-session limit orders (`--session RTH`). Stops and targets are monitored levels, not resting broker orders.
- Every new order requires a dry run, user review of the exact ticker/side/quantity/limit, and a matching confirmation code. An auditor approval is only a proposal for human review.
- Keep tokens, OAuth callback URLs, and credential contents out of chat, reports, tickets, logs, dashboard data, and this file.
- Cloud agents stop on missing or expired authentication. They do not initiate OAuth. The user uploads `token.json` and `config.json` through the QCA files interface personally. The CLI encrypts the token against the host OS keyring, so a token file copied from macOS is not portable to a Linux sandbox.
- Deployment runs start with fresh filesystems. Locally installed CLI files and authentication do not persist automatically.
- The new coordinator workflow is read-only. Existing schedules remain attached to the legacy agent until separately migrated and validated.

## Closed universe and portfolio rules

Trade only the ten tickers and ballast set in `dashboard/data/config.json`; do not duplicate that configuration in code. When invested, hold at least three distinct tickers. At three or more names, include at least one ballast name. Keep each asset at or below 40% of net assets, long-only and cash-only, with at least 10% cash after proposed BUY fills.

Entry proposals require Overweight or Hold, score at least 70, R:R at least 1.8, and stop distance no more than 1.5 ATR. Overweight and Hold positions are capped at 20% and 8% of net assets respectively. Per-trade risk is at most 1.5% of equity, or 0.75% when the daily circuit breaker is active. Reject duplicate held/open BUYs and stop at 200 executed orders per day.

See `qoder_hackathon_strategy.md` for the strategy rationale and `dashboard/data/decision_log_schema.md` for the audit-log contract.

## Local workflow

Run commands from the project root. The moomoo CLI is at `~/.moomoo/bin/moomoo`; scripts also resolve it through `PATH`.

```bash
# Read-only account, basket, orders, rule checks, and dashboard refresh
python3 scripts/trading_job.py --mode premarket
python3 scripts/trading_job.py --mode intraday
python3 scripts/trading_job.py --mode postclose

# Read-only exit evaluation; writes state and proposed SELL tickets only
python3 scripts/exit_monitor.py

# Read-only broker-history reconciliation; appends evidence, never decisions or orders
python3 scripts/reconcile_outcomes.py

# Offline tests and credential-free fixture demo; no CLI, network, or account access
python3 -m unittest discover -s tests
python3 scripts/fixture_demo.py

# Static dashboard
python3 -m http.server 8787 --directory dashboard
# Open http://localhost:8787
```

`dashboard/` is a static site with no backend. The reporter overwrites account, positions, open-order, and equity snapshots and writes markdown reports. The dashboard reads those files directly; QCA reports are separate artifacts and do not update the local dashboard. `reconcile_outcomes.py` reads broker order history and appends only newly observed states to `broker_outcomes.jsonl`, linked to decisions by timestamp plus ticker; ambiguous or unmatched submissions stay unverified.

### Order execution

The only local broker-writing entry point is `scripts/place_orders.py`:

```bash
python3 scripts/place_orders.py --ticket dashboard/data/tickets/TICKET.json
python3 scripts/place_orders.py --ticket dashboard/data/tickets/TICKET.json --execute CODE
```

Run the identical ticket for both steps. The second command is permitted only after the user approves the exact dry-run details and supplies/authorizes use of its code. Reuse of a code for changed ticket content must fail. SELL proposals from the exit monitor follow the same gate. Dry runs do not append synthetic decision-log rows.

Local script versions at the verification timestamp:

| Script | SHA-256 prefix |
| --- | --- |
| `scripts/trading_job.py` | `56ac2584b4c7` |
| `scripts/place_orders.py` | `6bc4f1d4f56c` |
| `scripts/exit_monitor.py` | `23265185c2db` |
| `scripts/trading_calendar.py` | `9c1e8ad3303d` |
| `scripts/validation.py` | `34b59001a519` |
| `scripts/fixture_demo.py` | `2549f6a3e11b` |
| `scripts/reconcile_outcomes.py` | `acd40986dc3e` |
| `scripts/package_submission.py` | `9840bdde56c0` |
| `dashboard/app.js` | `a6b9fe35aba1` |

Validation: **91 offline tests passed** at the verification timestamp. Browser QA confirmed snapshot freshness, exposure and monitored-stop risk, populated stops/targets/ratings, filled-order exclusion, decision filters, expandable rationale and broker evidence, print controls, horizontal table scrolling, and no console errors. All three recorded submitted entries are linked to their actual broker orders and fills; repeated reconciliation appends no duplicate state. Desktop/mobile screenshots and source timestamps are in `dashboard/evidence/`. Independent human-approval events and ticket-hash chains are unavailable and are not claimed.

Final evidence freeze, **2026-11-29**: the broker `sim order list` endpoint returns a backend business error after the competition close, while funds, positions, and order-history reconciliation still respond. `trading_job.py` gained an explicit archival `--skip-orders` flag (SHA-256 prefix `688216d6da07`) that preserves the previous open-order file and daily order counters and records a NOTE in the report; it is not for normal operation. The final 2026-11-27 post-close snapshot (net assets $103,763.95) and final desktop/mobile captures are indexed in `dashboard/evidence/manifest.json`. The fill-aware exit monitor was not rerun post-window; broker reconciliation appended 0 events, and all 91 offline tests plus the fixture demo passed again.

## Qoder Cloud Agents

Workspace: Personal, `ws_00we1y4sriadcc3wb7kz` (`can_write: true`). Hosted environment: `env_00we8uct1883lt90kt2l`. New agents use model `gmodel_latest` (GLM-5.4), effort `high`, default 200,000-token context window, version `1`.

### Real multi-agent workflow

| Role | Agent ID | Tools and skills | Responsibility |
| --- | --- | --- | --- |
| Coordinator | `agent_00whqoqtqjbpcddgqmaf` | Read, Glob, Grep, DeliverArtifacts; no skills, shell, or broker | Delegates to both subagents, reconciles their outputs, and produces a human-review proposal |
| Researcher | `agent_00whqnb40obggozqe5kb` | Read, Glob, Grep, Bash, DeliverArtifacts; six market-data skills | Evidence-backed research and candidate JSON; no order writes or OAuth |
| Risk Auditor | `agent_00whqncq5b2tcyeat7pp` | Read, Glob, Grep, DeliverArtifacts; no skills, shell, or broker | Independent rule audit; returns approved, vetoed, or fixture_valid |

Researcher skill IDs, all custom and following `latest`:

- `skill_00we2vrs9bsw00fhvuyz` — moomoo-quote
- `skill_00we2vas3rjsxzzh1yd2` — moomoo-news-search
- `skill_00we2wbucynltn5qkmpk` — moomoo-stock-digest
- `skill_00we2ua0gjbb5p13t6bw` — moomoo-comment-sentiment
- `skill_00we2xljv3sw0kzkx9bl` — moomoo-unusual-technical-signal-alerts
- `skill_00we2x3j2yc5c4uzz7u0` — moomoo-unusual-capital-flows

Coordinator flow: **Researcher -> complete audit packet -> Risk Auditor -> reconciled report**. Missing authentication, malformed output, or failed delegation fails closed. Fixture data can produce `fixture_valid`, never live `approved`. No cloud Executor was created; execution stays in the local confirmation-gated script.

Validation session `sess_00whqperc0b28c1o2p6p` completed with status `idle`. Event history proves both delegations and the final coordinator reconciliation. Verdict: `fixture_valid`; all applicable fixture guardrails passed; `human_action_required=true`; `orders_submitted=0`. The report was delivered inline because no artifact-delivery tool was registered in that session. No CLI, account, or broker calls were made.

Real-data attempt `sess_00wrtpgz5c741lahopz9` (2026-11-27, credentials mounted from QCA files) completed `idle` with both delegations proven: Researcher thread `sthr_00wrtquxe8f0gutyjfu3`, Risk Auditor thread `sthr_00wrtvdv2d05ce8s04mz`. Authentication failed 1 of 4 checks; only `api_base` passed. Verdict: `vetoed`, NO ACTION on all ten names, `orders_submitted=0`. Artifact `file_00wru4jyds2dc4hcoo3h` (4,743 bytes) records the run. Root cause is environmental: the CLI encrypts `token.json` against the host OS keyring (macOS Keychain; `org.freedesktop.secrets` on Linux), and a file copied from macOS cannot be decrypted in the Linux sandbox. `config.json` also pins `token_file` to `/Users/erickchandra/.moomoo/token.json`. Uploading the two files is therefore necessary but not sufficient; no schedule was mounted or migrated. After the run, both credential mounts were detached and the staged `/root/.moomoo/token.json` and `/root/.moomoo/config.json` copies were deleted and verified absent. The uploaded file objects `file_00wrtk12518ua4ujk189` and `file_00wrtk39fcg74yhpwphh` still exist in QCA Files until the user deletes them with `DELETE /api/v1/cloud/files/{file_id}`; the connector exposes no file-delete tool. The report artifact stays mounted.

### Existing scheduled deployments

These remain on legacy agent `agent_00we2icqb979c3hiw5i7` (`moomoo-paper-trader`, version `4`, model `auto`, all 11 uploaded skills). They have not been migrated to the multi-agent coordinator.

| Deployment | ID | Cron, America/New_York | Boundary |
| --- | --- | --- | --- |
| Premarket brief | `dep_00wgm6mk62fb5qi5xz00` | `0 9 * * 1-5` | Read-only |
| Intraday monitor | `dep_00wgm6nmt2fia5ddqzs5` | `0 11,13,15 * * 1-5` | Existing prompt permits only a stop/target exit; no entries |
| Post-close review | `dep_00wgm6o54bjltah1eoub` | `30 16 * * 1-5` | Read-only |

Scheduled deployment authentication remains blocked. The 2026-11-26 inspection found `resources=[]` on all three deployments; the 2026-11-27 validated attempt showed that mounting the uploaded `token.json` is not enough because the token is OS-keyring-encrypted and machine-bound. Do not attach credentials to these deployments unchanged, and do not treat them as authenticated automation. Any re-run requires a credential that can decrypt in a fresh Linux sandbox; simply re-uploading the macOS token file cannot work. Do not print or commit either file.

## Change discipline

- Re-read files before editing because several agents may share this workspace.
- Preserve append-only decision and broker-evidence history and idempotent snapshot writes.
- Add offline coverage for every changed trading rule and run the full suite.
- Browser-test dashboard behavior after UI changes; type checks and unit tests alone do not prove the UI works.
- Keep `TODO.md` current with completed work and remaining human actions.
- Do not claim cloud authentication, live orchestration, or deployment migration until its actual QCA run verifies it.
