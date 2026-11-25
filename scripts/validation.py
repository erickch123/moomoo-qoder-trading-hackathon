#!/usr/bin/env python3
"""Pure structural validation for order tickets and dashboard configuration.

These checks run before account or market-data access. Numeric trading-level and
score business rules remain in place_orders.py.
"""

import math
import re


TICKER_RE = re.compile(r"US\.[A-Z0-9]+(?:[.-][A-Z0-9]+)*")
COMMON_REQUIRED = ("ticker", "qty", "limit_price")
BUY_REQUIRED = COMMON_REQUIRED + (
    "stop",
    "target",
    "researcher_rating",
    "trend_score",
    "flow_score",
    "thesis_summary",
)
SELL_REQUIRED = COMMON_REQUIRED + ("thesis_summary",)


class ValidationError(ValueError):
    """An actionable input error that does not echo submitted values."""

    def __init__(self, subject, errors):
        self.subject = subject
        self.errors = list(errors)
        details = "\n".join(f"  - {error}" for error in self.errors)
        super().__init__(f"Invalid {subject}:\n{details}")


def _is_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return not isinstance(value, float) or math.isfinite(value)


def _valid_ticker(value):
    return isinstance(value, str) and TICKER_RE.fullmatch(value) is not None


def _check_ticker(value, path, errors):
    if not _valid_ticker(value):
        errors.append(f"{path} must be an uppercase, full market-prefixed ticker such as US.AAPL")
        return False
    return True


def _check_required(row, required, path, errors):
    for field in required:
        if field not in row:
            errors.append(f"{path}.{field} is required")


def _check_common_order(order, path, errors):
    _check_required(order, COMMON_REQUIRED, path, errors)

    if "ticker" in order:
        _check_ticker(order["ticker"], f"{path}.ticker", errors)
    if "qty" in order:
        qty = order["qty"]
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            errors.append(f"{path}.qty must be a positive integer")
    if "limit_price" in order:
        limit = order["limit_price"]
        if not _is_number(limit) or limit <= 0:
            errors.append(f"{path}.limit_price must be a finite positive number")


def validate_ticket(ticket):
    """Raise ValidationError unless a ticket is safe to pass to business rules."""
    if not isinstance(ticket, dict):
        raise ValidationError("ticket", ["top level must be a JSON object"])

    errors = []
    orders = ticket.get("orders")
    skips = ticket.get("skips")
    if not isinstance(orders, list):
        errors.append("orders must be an array")
        orders = []
    if not isinstance(skips, list):
        errors.append("skips must be an array")
        skips = []

    seen_orders = set()
    for index, order in enumerate(orders):
        path = f"orders[{index}]"
        if not isinstance(order, dict):
            errors.append(f"{path} must be an object")
            continue

        _check_common_order(order, path, errors)
        side = order.get("side", "BUY")
        valid_side = isinstance(side, str) and side.upper() in {"BUY", "SELL"}
        if not valid_side:
            errors.append(f"{path}.side must be BUY or SELL when supplied")
        else:
            required = BUY_REQUIRED if side.upper() == "BUY" else SELL_REQUIRED
            _check_required(order, required, path, errors)

        thesis = order.get("thesis_summary")
        if "thesis_summary" in order and (not isinstance(thesis, str) or not thesis.strip()):
            errors.append(f"{path}.thesis_summary must be a non-empty string")

        ticker = order.get("ticker")
        if _valid_ticker(ticker):
            if ticker in seen_orders:
                errors.append(f"{path}.ticker duplicates another order; each ticker may appear only once")
            seen_orders.add(ticker)

    seen_skips = set()
    for index, skip in enumerate(skips):
        path = f"skips[{index}]"
        if not isinstance(skip, dict):
            errors.append(f"{path} must be an object")
            continue
        if "ticker" not in skip:
            errors.append(f"{path}.ticker is required")
        else:
            _check_ticker(skip["ticker"], f"{path}.ticker", errors)
        reason = skip.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{path}.reason must be a non-empty string")

        ticker = skip.get("ticker")
        if _valid_ticker(ticker):
            if ticker in seen_skips:
                errors.append(f"{path}.ticker duplicates another skip")
            if ticker in seen_orders:
                errors.append(f"{path}.ticker also appears in orders; choose one action per ticker")
            seen_skips.add(ticker)

    if errors:
        raise ValidationError("ticket", errors)


def validate_config(config):
    """Raise ValidationError unless the fixed universe configuration is usable."""
    if not isinstance(config, dict):
        raise ValidationError("config", ["top level must be a JSON object"])

    errors = []
    basket = config.get("basket")
    if not isinstance(basket, list) or not basket:
        errors.append("basket must be a non-empty array")
        basket = []

    basket_tickers = set()
    for index, entry in enumerate(basket):
        path = f"basket[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{path} must be an object")
            continue
        if "ticker" not in entry:
            errors.append(f"{path}.ticker is required")
            continue
        ticker = entry["ticker"]
        if _check_ticker(ticker, f"{path}.ticker", errors):
            if ticker in basket_tickers:
                errors.append(f"{path}.ticker duplicates an earlier basket entry")
            basket_tickers.add(ticker)

    ballast = config.get("ballast")
    if not isinstance(ballast, list):
        errors.append("ballast must be an array containing a subset of basket tickers")
        ballast = []

    seen_ballast = set()
    for index, ticker in enumerate(ballast):
        path = f"ballast[{index}]"
        if _check_ticker(ticker, path, errors):
            if ticker in seen_ballast:
                errors.append(f"{path} duplicates an earlier ballast entry")
            if ticker not in basket_tickers:
                errors.append(f"{path} must also appear in basket")
            seen_ballast.add(ticker)

    starting_equity = config.get("starting_equity")
    if not _is_number(starting_equity) or starting_equity <= 0:
        errors.append("starting_equity must be a finite positive number")

    if errors:
        raise ValidationError("config", errors)
