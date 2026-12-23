"""OpenRouter credits and key limit. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, optional, report, request, usd, window

API = "https://openrouter.ai/api/v1"


def key_limit(data):
    """The spending cap of one key. limit_reset is "daily", "weekly", "monthly" or null."""
    limit, left, span = data["limit"], data.get("limit_remaining"), data.get("limit_reset")
    if left is not None:
        used = limit - max(0, min(limit, left))
    else:
        used = data.get(f"usage_{span}") if span else None
        used = data["usage"] if used is None else used
    return amount(f"Key limit, {span}" if span else "Key limit", used, limit, unit="$",
                  duration={"daily": 86400, "weekly": 604800}.get(span))


def parse(credits, key):
    """Either reply can be empty: not every key may see both."""
    windows = []
    if credits:
        data = credits["data"]
        windows.append(window("Credits", money=f"{usd(max(0, data['total_credits'] - data['total_usage']))} left"))
    data = key.get("data") or {}
    if (data.get("limit") or 0) > 0:
        windows.append(key_limit(data))
    elif data and not data.get("is_management_key"):  # A management key makes no model calls of its own.
        name, spent = ("All time", data["usage"]) if data.get("usage_monthly") is None else ("Month", data["usage_monthly"])
        windows.append(window(name, money=f"{usd(spent)} spent with this key"))
    if not windows:
        raise LimitError("OpenRouter sent no credits or key limit")
    return report("OpenRouter", windows, logs="openrouter")


def fetch(key):
    credits = optional(f"{API}/credits", bearer(key))
    ask = optional if credits else request  # One of the two is enough.
    return [parse(credits, ask(f"{API}/key", bearer(key)))]


SOURCES = [key_source("openrouter", "OpenRouter", "OPENROUTER_API_KEY", "An API key from openrouter.ai/keys", fetch)]
