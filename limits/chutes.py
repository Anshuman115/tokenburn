"""Chutes quotas. Format from CodexBar (MIT)."""
from urllib.parse import quote

from .common import LimitError, amount, bearer, key_source, optional, report, request, window

API = "https://api.chutes.ai/users/me"
ROLLING = ("four_hour", "fourHour", "rolling_window", "rolling_4h", "rolling4h")
NAMES = {240: "4 hours", 43200: "Month"}


def one(quota, name=None):
    minutes = quota.get("window_minutes") or {"4 hours": 240}.get(name)
    name, duration = name or NAMES.get(minutes, "Quota"), minutes and minutes * 60
    resets_at = quota.get("reset_at") or quota.get("resets_at")
    used, left = quota.get("usage_percent", quota.get("percent_used")), quota.get("percent_remaining")
    if used is not None or left is not None:  # From 0 to 100, so 1 is one percent.
        return window(name, left / 100 if used is None else 1 - used / 100, resets_at, duration)
    used, left = quota.get("requests", quota.get("used")), quota.get("remaining")
    limit = quota.get("limit", quota.get("quota"))
    if not limit or (used is None and left is None):
        return None
    return amount(name, used, limit, left, quota.get("unit") or "credits", resets_at, duration)


def unwrap(reply):
    """The body, which can be inside data."""
    return reply.get("data") or reply if isinstance(reply, dict) else reply


def parse(body):
    """The four-hour and monthly windows, where the reply has them."""
    rolling = next((body[key] for key in ROLLING if body.get(key)), None)
    return [w for w in (rolling and one(rolling, "4 hours"), body.get("monthly") and one(body["monthly"], "Month")) if w]


def listed(key):
    """The quotas of the account. A quota says how much is allowed, and a second reply how much is used."""
    body = unwrap(optional(f"{API}/quotas", bearer(key)))
    if isinstance(body, dict):
        if not isinstance(body.get("quotas"), list):
            return parse(body)
        body = body["quotas"]
    windows = []
    for quota in body:
        if "chute_id" in quota:
            quota |= unwrap(optional(f"{API}/quota_usage/{quote(str(quota['chute_id']), safe='')}", bearer(key)))
        windows.append(one(quota))
    return [w for w in windows if w]


def fetch(key):
    body = unwrap(request(f"{API}/subscription_usage", bearer(key)))
    windows = parse(body)
    if len(windows) < 2:
        known = {w["name"] for w in windows}
        windows += [w for w in listed(key) if w["name"] not in known]
    subscription = body.get("subscription") or {}
    inactive = subscription.get("active") is False
    if not windows:
        raise LimitError("This Chutes account has no active subscription" if inactive else "Chutes sent no quota")
    return [report("Chutes", windows, plan="No active subscription" if inactive else subscription.get("plan_name"))]


SOURCES = [key_source("chutes", "Chutes", "CHUTES_API_KEY", "An API key from chutes.ai", fetch)]
