# Moomoo × Qoder AI Trading Agent Challenge — Submission Guide

Verification state: **2026-11-26T19:52:34Z**. This guide separates real competition paper-account evidence, credential-free fixture evidence, and work still blocked. It does not verify that the competition entry itself has been submitted.

## Reviewer summary

This project is a long-only, cash-only US equities system for competition paper account **5829931**. It combines evidence-led research, independent rule checks, monitored exits, a static audit dashboard, and a local execution gate that requires human review of the exact order plus a matching confirmation code.

The central design choice is separation of authority:

1. **Researcher** produces a rating, thesis, and candidate levels.
2. **Risk Auditor** independently approves or vetoes the proposal.
3. **Coordinator** reconciles their outputs into a human-review report.
4. **Local executor** alone can write to the broker, and only after an identical-ticket dry run and exact-order confirmation.

There is **no cloud Executor**. An auditor approval is not a fill, and a fill is not retroactive proof of a separately recorded human-approval event.

## Demonstrable evidence

| Claim | Evidence | Evidence type |
| --- | --- | --- |
| Ten-name closed universe, ballast rule, concentration/cash/risk caps | `dashboard/data/config.json`, `scripts/place_orders.py`, `tests/test_rules.py` | Production rules exercised offline |
| Stop, target, breakeven, scale-out, trailing, time-stop, and EMA exits | `scripts/exit_monitor.py`, `tests/test_rules.py`, `tests/test_scenarios.py` | Production rules exercised offline; proposals remain human-gated |
| Three actual competition paper entries | `dashboard/data/decision_log.jsonl` and `dashboard/data/broker_outcomes.jsonl` | Real recorded decisions plus read-only broker order history |
| Correct broker order/fill linkage | AAPL order **3303855**, 57 filled at **346.50**; COST order **3303856**, 18 filled at broker-reported **954.08** against a **1058.00** limit; TSLA order **3303857**, 21 filled at **376.50** | Real broker evidence; COST cause remains unknown |
| Deliberate vetoes and NO ACTION decisions | 17-row decision audit, including rejected research reviews | Real recorded decisions; rejected rows have no broker orders |
| Real Coordinator → Researcher → Risk Auditor resources | Agent IDs and tool boundaries in `AGENTS.md` | Retrieved QCA configuration |
| Multi-agent delegation and reconciliation | Fixture session `sess_00whqperc0b28c1o2p6p` (`fixture_valid`); real-data attempt `sess_00wrtpgz5c741lahopz9` (`vetoed`, auth failed, artifact `file_00wru4jyds2dc4hcoo3h`); both `orders_submitted=0` | **Fixture validation plus a fail-closed real-data attempt**, not authenticated real-data orchestration |
| Reproducibility without credentials | `python3 scripts/fixture_demo.py` and **91 passing offline tests** | Credential-free, deterministic local verification |
| Responsive audit dashboard | `dashboard/evidence/manifest.json` and four visually inspected PNGs | Real static snapshots plus browser QA; no order submission during capture |

The captured real-account snapshot dated **2026-11-25T14:10:46-05:00** shows net assets **$103,080.40**, cash **$55,166.59**, invested value **$47,913.81**, and open AAPL/COST/TSLA positions. The final post-close refresh, recorded **2026-11-29T04:14:15-05:00** for the **2026-11-27** session, shows net assets **$103,763.95**, cash **$55,166.59**, invested value **$48,597.36**, unrealized P&L **$3,766.92**, derived realized P&L **-$2.97**, and the same three open positions. These are timestamped snapshots, not a claim of final competition ranking. The dashboard intentionally displays its stale-data state.

## Five-minute demo

The demo places **no orders** and needs no moomoo credentials.

### 1. Architecture and safety — 45 seconds

Open `AGENTS.md` and `qoder_hackathon_strategy.md`. Show the read-only cloud roles and the separate local execution gate. Emphasize account 5829931-only, RTH limit orders, monitored rather than resting stops, and fail-closed authentication.

### 2. Credential-free fixture — 45 seconds

From the project root:

```bash
python3 scripts/fixture_demo.py
```

The run uses bundled BUY/SELL fixtures through production validation functions, prints `FIXTURE ONLY` and `orders_submitted=0`, and makes no CLI, network, account, broker, log, or dashboard writes.

### 3. Offline verification — 45 seconds

```bash
python3 -m unittest discover -s tests
```

Expected result at the recorded verification state: **91 tests pass**. Coverage includes structural validation before account access, entry and portfolio rules, fill-aware exits, trading-calendar edge cases, deterministic stress scenarios, fixture isolation, and idempotent broker reconciliation.

### 4. Real-account dashboard — 2 minutes

```bash
python3 -m http.server 8787 --directory dashboard
```

Open `http://localhost:8787`.

- Show the explicit snapshot timestamp/staleness banner, account exposure, and remaining risk to monitored stops.
- Show AAPL/COST/TSLA positions and their monitored levels.
- Filter the decision audit to `US.COST`, then to vetoed rows to demonstrate a real empty state.
- Reset the filter and expand COST rationale/evidence. The display separates the recorded submitted action from broker order **3303856**, requested/filled quantity, **1058.00** limit, and **954.08** average fill.
- Show AAPL and TSLA to confirm that batched timestamps do not cross-link evidence.
- Use Print / save report for a static reviewer copy.

Final desktop and mobile evidence files are indexed in `dashboard/evidence/manifest.json`.

### 5. Qoder Cloud Agents truth statement — 45 seconds

Show the Coordinator, Researcher, and Risk Auditor IDs in `AGENTS.md` and name fixture session `sess_00whqperc0b28c1o2p6p`. Its event history proves both delegations and final reconciliation, but only on fixture data.

Then state the limitation: the three existing schedules remain on the legacy agent with no mounted file resources. A real-data coordinator attempt, `sess_00wrtpgz5c741lahopz9` (2026-11-27), did run both delegations but failed at authentication and returned `vetoed` / NO ACTION with `orders_submitted=0`; no schedule migration is claimed.

## Reproducing broker evidence

With separately authorized local moomoo authentication already available:

```bash
python3 scripts/reconcile_outcomes.py
```

This performs a read-only order-history query. It accepts only exact recorded submitted actions, rejects ambiguous matches, and appends previously unseen broker states using deterministic evidence keys. It never rewrites decision history or places an order. At the recorded verification state, the first run appended three events, the identical second run appended zero, and zero submitted decisions remained unmatched.

Do not include `token.json`, `config.json`, OAuth callback URLs, or credential contents in a submission archive or screenshot.

## Known limitations and open items

- **Authenticated QCA operation is incomplete.** Both credential files were uploaded and mounted, but the uploaded `token.json` is encrypted against the macOS Keychain and cannot be decrypted in the Linux sandbox, so the real-data run failed closed. A schedule migration remains blocked until a sandbox-decryptable credential exists.
- **No independent human-approval chain is retained.** The dashboard has auditor verdicts, recorded actions, and broker evidence, but no separate ticket-hash/confirmation-event proof of user approval.
- **COST is unresolved.** The 103.92 limit-to-average-fill difference is not explained by the documented 30.00 adjustment. Available fee/cash-log probes supplied no additional authoritative records; no cause is inferred.
- **Automation is not yet authenticated.** Local manual runs are the verified operating path. Existing cloud schedules are not represented as working automation.
- **Snapshots can be stale.** The dashboard displays age rather than presenting old prices as live.
- **Post-window order-list endpoint is unavailable.** After the competition close, `moomoo sim order list` returns a backend business error while funds, positions, and order-history reconciliation still work. The final snapshot therefore used `trading_job.py --mode postclose --skip-orders`, which preserves the previous empty open-order file and daily order counters and records a NOTE in the report. The fill-aware exit monitor was not rerun because it requires that order list; no exits were executable after the window regardless. Broker reconciliation on 2026-11-29 appended 0 events, with 3 already recorded and 0 submitted decisions unmatched.
- **Submission and final ranking are external.** This repository does not prove that the final entry was submitted or predict a leaderboard result.

## Submission package pointers

- Orientation for a fresh reader: `README.md`
- Ten-slide submission deck: `submission/Moomoo_Qoder_Submission.pptx`
- Deck on Qoder Sites (public): https://moomoo-qoder-submission-deck-j78mz7mc1kl.qoder.website — the same slides rendered to images in `deck-site/`
- Packaged repository archive: `submission/moomoo-qoder-trading-agent.zip`, rebuilt with `python3 scripts/package_submission.py`
- Operating contract and cloud IDs: `AGENTS.md`
- Strategy and risk rationale: `qoder_hackathon_strategy.md`
- Immediate operator state: `TODO.md`
- Engineering verification tickets: `IMPROVEMENT_TRACKER.md`
- Dashboard contract: `dashboard/README.md`
- Decision and broker-evidence schema: `dashboard/data/decision_log_schema.md`
- Visual evidence index: `dashboard/evidence/manifest.json`
