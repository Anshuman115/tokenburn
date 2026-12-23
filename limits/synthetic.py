"""Synthetic quotas. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, number, report, request, window


def percent(name, quota, duration):
    """percentRemaining is from 0 to 100. nextRegenAt gives back only a slice, so it is not a reset."""
    return window(name, quota["percentRemaining"] / 100, duration=duration)


def requests(name, quota, duration=None):
    return amount(name, quota["requests"], quota["limit"], unit="requests", resets_at=quota.get("renewsAt"), duration=duration)


def parse(reply):
    body, windows = reply.get("data") or reply, []
    if plan := body.get("planWeeklyLimit"):
        windows.append(percent("Week", plan, 604800))  # Plans that have it no longer enforce the older two.
    else:
        if quota := body.get("rollingFiveHourLimit"):
            windows.append(amount("5 hours", limit=quota["max"], left=quota["remaining"], unit="requests", duration=18000))
        if quota := body.get("weeklyTokenLimit"):
            most, left = number(quota.get("maxCredits")), number(quota.get("remainingCredits"))
            windows.append(amount("Week", limit=most, left=left, unit="$", duration=604800) if most and left is not None
                           else percent("Week", quota, 604800))
    if search := (body.get("search") or {}).get("hourly"):
        windows.append(requests("Search, hourly", search, 3600))
    if not windows and body.get("subscription"):  # Retired. Still sent beside the newer limits, but no longer counted.
        windows.append(requests("Requests", body["subscription"]))
    if not windows:
        raise LimitError("Synthetic sent no quota")
    return report("Synthetic", windows, plan=body.get("plan"), logs="synthetic")


def fetch(key):
    return [parse(request("https://api.synthetic.new/v2/quotas", bearer(key)))]


SOURCES = [key_source("synthetic", "Synthetic", "SYNTHETIC_API_KEY", "An API key from the synthetic.new dashboard", fetch)]
