"""Munito spend limits. Format from CodexBar (MIT)."""
from common import setting

from .common import Source, amount, bearer, needs, number, report, request

PERIODS = {"day": ("Day", 86400), "month": ("Month", None)}


def key():
    return setting("MUNITO_API_KEY") or setting("MUNITO_ADMIN_KEY")


def fetch():
    data = request("https://api.munito.ai/admin/v1/limits", bearer(key()))
    windows = []
    for period in data["periods"]:
        if period["period"] in PERIODS:
            name, duration = PERIODS[period["period"]]
            # stopped_until is set only after the limit is reached.
            windows.append(amount(name, number(period["spent_usd"]), number(period.get("limit_usd")), unit="$",
                                  resets_at=period.get("stopped_until"), duration=duration))
    return [report("Munito", windows, plan=data.get("usage_tier"))]


SOURCES = [Source("munito", "Munito", needs("MUNITO_API_KEY", "A Munito admin key with the Read account data permission"),
                  lambda: bool(key()), fetch)]
