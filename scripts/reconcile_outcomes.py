#!/usr/bin/env python3
"""Append broker order evidence linked to recorded submitted decisions.

Read-only against the broker. Existing decision and evidence records are never
rewritten; repeated runs append only previously unseen broker state changes.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import trading_job as job

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dashboard" / "data"
DECISIONS = DATA / "decision_log.jsonl"
OUTCOMES = DATA / "broker_outcomes.jsonl"
SOURCE = "moomoo sim order history"
ACTION = re.compile(r"^(BUY|SELL) (\d+) @ (\d+(?:\.\d+)?) limit \(submitted\)$")
SIDES = {1: "BUY", 2: "SELL"}


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line_number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number} is not a JSON object")
        rows.append(value)
    return rows


def fetch_order_history():
    raw = job.run_json("sim", "order", "history", "-a", job.ACCOUNT, "-m", job.MARKET)
    data = raw.get("data") if isinstance(raw, dict) else None
    orders = data.get("orders") if isinstance(data, dict) else None
    pagination = raw.get("pagination", {}) if isinstance(raw, dict) else {}
    if pagination.get("has_more"):
        raise RuntimeError("order history is paginated; refusing an incomplete reconciliation")
    if not isinstance(orders, list) or any(not isinstance(row, dict) for row in orders):
        raise RuntimeError("unrecognised order-history payload")
    return orders


def broker_time(value):
    if value in (None, ""):
        return None
    return datetime.fromtimestamp(int(value) / 1_000_000, timezone.utc).astimezone(job.ET)


def submitted_action(entry):
    if entry.get("auditor_verdict", {}).get("status") != "approved":
        return None
    match = ACTION.fullmatch(str(entry.get("action_taken", "")))
    if not match:
        return None
    side, qty, limit = match.groups()
    return {"side": side, "qty": int(qty), "limit": float(limit)}


def match_order(entry, orders):
    action = submitted_action(entry)
    if not action:
        return None
    linked_id = entry.get("broker_order_id")
    if linked_id is not None:
        matches = [row for row in orders if str(row.get("order_id")) == str(linked_id)]
        return matches[0] if len(matches) == 1 else None

    candidates = []
    for row in orders:
        if job.ticker_of(row) != entry.get("ticker"):
            continue
        if SIDES.get(row.get("side")) != action["side"]:
            continue
        if job.num(row.get("qty")) != action["qty"]:
            continue
        if job.num(row.get("price")) != action["limit"]:
            continue
        candidates.append(row)
    if len(candidates) == 1:
        return candidates[0]

    try:
        decision_time = datetime.fromisoformat(entry["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None
    nearby = []
    for row in candidates:
        created = broker_time(row.get("create_time"))
        if created and abs((created - decision_time).total_seconds()) <= 300:
            nearby.append(row)
    return nearby[0] if len(nearby) == 1 else None


def evidence_event(entry, order, observed_at):
    order_id = str(order.get("order_id") or "")
    if not order_id:
        raise ValueError("broker order is missing order_id")
    status_code = int(order.get("status"))
    created = broker_time(order.get("create_time"))
    updated = broker_time(order.get("update_time"))
    filled_qty = job.num(order.get("cum_qty"), 0)
    avg_fill = job.num(order.get("avg_fill_price"))
    fingerprint = "|".join(str(value) for value in (
        entry["timestamp"], order_id, status_code, filled_qty, avg_fill,
        order.get("update_time"),
    ))
    return {
        "evidence_key": hashlib.sha256(fingerprint.encode()).hexdigest(),
        "observed_at": observed_at,
        "decision_timestamp": entry["timestamp"],
        "ticker": entry["ticker"],
        "source": SOURCE,
        "broker_order_id": order_id,
        "side": SIDES.get(order.get("side")),
        "order_status": job.ORDER_STATUSES.get(status_code, f"Unknown ({status_code})"),
        "status_code": status_code,
        "requested_qty": job.num(order.get("qty")),
        "filled_qty": filled_qty,
        "limit_price": job.num(order.get("price")),
        "avg_fill_price": avg_fill,
        "broker_created_at": created.isoformat(timespec="seconds") if created else None,
        "broker_updated_at": updated.isoformat(timespec="seconds") if updated else None,
    }


def reconcile(decisions, orders, observed_at):
    events = []
    unmatched = []
    for entry in decisions:
        if not submitted_action(entry):
            continue
        order = match_order(entry, orders)
        if order is None:
            unmatched.append(entry.get("timestamp"))
            continue
        events.append(evidence_event(entry, order, observed_at))
    return events, unmatched


def append_new_events(path, events):
    existing = {row.get("evidence_key") for row in read_jsonl(path)}
    added = 0
    with path.open("a") as handle:
        for event in events:
            if event["evidence_key"] in existing:
                continue
            handle.write(json.dumps(event) + "\n")
            existing.add(event["evidence_key"])
            added += 1
    return added


def main():
    observed_at = datetime.now(job.ET).isoformat(timespec="seconds")
    decisions = read_jsonl(DECISIONS)
    events, unmatched = reconcile(decisions, fetch_order_history(), observed_at)
    added = append_new_events(OUTCOMES, events)
    print(
        f"Broker evidence: {added} appended, {len(events) - added} already recorded, "
        f"{len(unmatched)} submitted decisions unmatched."
    )
    if unmatched:
        print("Unmatched decision timestamps: " + ", ".join(str(value) for value in unmatched))
    print("Read-only broker query; orders_submitted=0; decision history unchanged.")


if __name__ == "__main__":
    main()
