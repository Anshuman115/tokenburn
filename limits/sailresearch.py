"""Sail Research balance and spend. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.sailresearch.com/v2/usage/summary?range=30d", bearer(key))
    if not data["available"] or not data["has_metronome_customer"]:
        raise LimitError("Sail Research has no billing data for this organization")
    # The reply names the range it used, which can be shorter than the one asked for. Amounts are cents.
    span = {"30d": "Last 30 days", "period": "Billing period"}.get(data["effective_range"], data["effective_range"])
    windows = [amount(span, data["period_spend"] / 100, unit="$")]
    if not data["balance_unavailable"]:
        windows.insert(0, amount("Balance", left=data["balance"] / 100, unit="$"))
    return [report("Sail Research", windows)]


SOURCES = [key_source("sailresearch", "Sail Research", "SAIL_API_KEY", "A Sail Research API key", fetch)]
