#!/usr/bin/env python3
"""US trading-session calendar backed by the read-only moomoo CLI.

The pure calculation functions accept injected session dates so rule tests do
not need CLI, network, or account access. A session date represents either a
full or shortened trading day; weekends and full market holidays are absent.

  sessions = fetch_us_sessions(start_date, end_date)
  days = trading_days_since(fill_date, today, sessions)
"""

from datetime import date, datetime

import trading_job as job

SESSION_TYPES = frozenset({"WHOLE", "MORNING", "AFTERNOON"})


class CalendarError(RuntimeError):
    """Raised when calendar data is missing, malformed, or insufficient."""


def _as_date(value, field):
    if isinstance(value, datetime):
        raise CalendarError(f"{field} must be a date or YYYY-MM-DD string, not a datetime")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise CalendarError(f"invalid {field}: {value!r}; expected YYYY-MM-DD") from exc
    raise CalendarError(f"invalid {field}: expected a date or YYYY-MM-DD string")


def normalise_sessions(session_dates):
    """Return a sorted, duplicate-free tuple of validated session dates."""
    if session_dates is None or isinstance(session_dates, (str, bytes)):
        raise CalendarError("session dates are missing or malformed")
    try:
        values = list(session_dates)
    except TypeError as exc:
        raise CalendarError("session dates must be an iterable of dates") from exc
    if not values:
        raise CalendarError("no US trading-session data; refusing to infer weekdays")
    return tuple(sorted({_as_date(value, "session date") for value in values}))


def parse_session_payload(payload):
    """Validate and extract session dates from a trading-days CLI payload."""
    if not isinstance(payload, dict) or not isinstance(payload.get("trading_days"), list):
        raise CalendarError("malformed trading-days response: trading_days list is required")

    sessions = []
    for index, row in enumerate(payload["trading_days"]):
        if not isinstance(row, dict):
            raise CalendarError(f"malformed trading-days row {index}: object required")
        sessions.append(_as_date(row.get("time"), f"trading-days row {index} time"))
        if row.get("trade_date_type") not in SESSION_TYPES:
            raise CalendarError(f"malformed trading-days row {index}: unknown trade_date_type")
        seconds = row.get("trade_second")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds <= 0:
            raise CalendarError(f"malformed trading-days row {index}: invalid trade_second")
    return tuple(sorted(set(sessions)))


def fetch_us_sessions(start, end):
    """Retrieve actual US sessions in the inclusive date range via trading_job."""
    start = _as_date(start, "calendar start")
    end = _as_date(end, "calendar end")
    if start > end:
        raise CalendarError("calendar start must not be after calendar end")

    payload = job.run_json(
        "trading-days", "--market", "US",
        "--start", start.isoformat(), "--end", end.isoformat(),
    )
    sessions = parse_session_payload(payload)
    if any(session < start or session > end for session in sessions):
        raise CalendarError("trading-days response contains a session outside the requested range")
    return sessions


def is_trading_session(day, session_dates):
    """Return whether day is explicitly present in the injected sessions."""
    day = _as_date(day, "day")
    return day in normalise_sessions(session_dates)


def latest_session_on_or_before(day, session_dates):
    """Return the latest explicit session on/before day, or fail if none exists."""
    day = _as_date(day, "day")
    eligible = [session for session in normalise_sessions(session_dates) if session <= day]
    if not eligible:
        raise CalendarError(f"no trading session on or before {day.isoformat()}")
    return eligible[-1]


def trading_days_since(fill_date, today, session_dates):
    """Count explicit sessions after fill_date through today, inclusive of today.

    The fill session itself is excluded. Weekends and full holidays are excluded
    because they are absent from session_dates; shortened sessions count once.
    No weekdays are invented when the supplied calendar is empty or malformed.
    """
    start = _as_date(fill_date, "fill date")
    end = _as_date(today, "today")
    sessions = normalise_sessions(session_dates)
    if start > end:
        raise ValueError("fill date must not be after today")
    return sum(start < session <= end for session in sessions)
