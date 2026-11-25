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
- `outcome`: `"OPEN" | "CLOSED_WIN" | "CLOSED_LOSS" | "PENDING" | null`. Update the relevant earlier line's outcome (or append a follow-up line referencing the same trade) once a position closes or a stop triggers — whichever is simpler for however the log is written.

The dashboard (`dashboard/app.js`) reads this file as JSONL and renders it
as a filterable table. Malformed or missing lines are skipped, not fatal.
