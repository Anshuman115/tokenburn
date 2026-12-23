"""Aixy gateway budgets. Format from CodexBar (MIT)."""
from common import epoch

from .common import LimitError, address, amount, bearer, key_source, number, report, request, window

SCOPES = {"organization": "Organization", "project": "Project", "team": "Team", "user": "User", "api_key": "Key"}


def fetch(key):
    base = address("AIXY_BASE_URL", "https://api.aixy-gateway.com").removesuffix("/v1")
    data = request(base + "/v1/usage", bearer(key))
    if data.get("object") != "key.usage" or data.get("currency") != "USD":
        raise LimitError("Aixy answered in a form that is not known")
    windows = [read(budget) for budget in data["budgets"]]
    usage = data.get("usage") or {}
    if usage.get("window") == "7d" and usage.get("spend_usd") is not None:
        windows.append(amount("Last 7 days, this key", number(usage["spend_usd"]), unit="$"))
    return [report("Aixy", windows, data["key"].get("name") or data["key"]["id"])]


def read(budget):
    name = f"{SCOPES[budget['scope']]} {budget['interval']}{', shared' if budget['shared'] else ''}"
    start, end = epoch(budget.get("starts_at")), epoch(budget.get("resets_at"))
    duration = end - start if start and end else None
    if budget["enforcement"] == "hard":
        state = budget["availability"]
        known, parts = state["status"] == "available", ("spent_usd", "reserved_usd")  # A request in flight holds a reserve.
    else:  # A budget that only warns has its spend one level up.
        name, state = f"{name}, warning only", budget
        known, parts = state["spend_status"] == "available", ("spend_usd",)
    if not known:
        return window(name, None, end, duration, "Unavailable")
    return amount(name, sum(number(state[part]) for part in parts), number(budget["limit_usd"]), unit="$", resets_at=end,
                  duration=duration)


SOURCES = [key_source("aixy", "Aixy", "AIXY_API_KEY", "An Aixy gateway API key", fetch,
                      optional={"AIXY_BASE_URL": "Address of your own gateway"})]
