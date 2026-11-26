# decision_log.jsonl schema

One JSON object per line (JSON Lines), appended — never rewritten — after
every Researcher/Executor/Risk Auditor pass, including trades that were
**rejected**. This is what strategy doc §9 ("Decision Log") refers to; the
format here is JSONL rather than the pipe-delimited example sketched in the
doc, because `thesis_summary` is free text and will contain commas/pipes —
JSONL avoids any delimiter-collision parsing bugs. Update the doc's §9 if
it still shows the pipe example.

Each line:

```json
{
  "timestamp": "2026-11-24T09:35:00-05:00",
  "ticker": "US.NVDA",
  "researcher_rating": "Overweight",
  "thesis_summary": "One paragraph from the Researcher's bull/bear/net-rating pass (§2.2).",
  "regime": "Trend",
  "scorecard_score": 78,
  "risk_reward": 2.1,
  "auditor_verdict": { "status": "approved", "reason": "All §7 checks passed." },
  "action_taken": "BUY 25 shares @ 142.30",
  "entry": 142.30,
  "stop": 137.10,
  "size_usd": 3557.50,
  "outcome": "OPEN"
}
```

Field notes:

- `ticker`: moomoo format, e.g. `US.NVDA` (strategy doc §1).
- `researcher_rating`: `"Overweight" | "Hold" | "Underweight"`.
- `regime`: `"Trend" | "Range" | "Event"` (§3).
- `scorecard_score`: 0–100 (§5).
- `auditor_verdict.status`: `"approved" | "vetoed"`. If vetoed, `action_taken` should be `"NO ACTION"` and `entry`/`stop`/`size_usd` should be `null`.
- `outcome`: `"OPEN" | "CLOSED_WIN" | "CLOSED_LOSS" | "PENDING" | null`. This is the originally recorded field, not independent broker verification.

Broker order evidence is appended separately to `broker_outcomes.jsonl` by `scripts/reconcile_outcomes.py`. Each evidence row references the original `decision_timestamp` and records the ticker, source, broker order ID, status, requested/filled quantities, limit, average fill, broker timestamps, and observation time. A deterministic `evidence_key` makes repeated reconciliation idempotent. Neither file is rewritten; an unmatched submitted decision remains visibly unverified rather than being linked speculatively. The dashboard joins evidence on **decision timestamp plus ticker**, because a batched review can give multiple tickers the same timestamp.

The dashboard (`dashboard/app.js`) reads both JSONL files and renders the decision log
as a filterable table. Malformed or missing lines are skipped, not fatal.
