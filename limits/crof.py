"""Crof requests and credits. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request, usd, window


def fetch(key):
    reply, windows = request("https://crof.ai/usage_api/", bearer(key)), []
    plan, left = reply.get("requests_plan"), reply.get("usable_requests")
    if plan is not None and left is not None:
        windows.append(amount("Requests", limit=plan, left=left, unit="requests"))
    windows.append(window("Credits", money=f"{usd(reply['credits'])} left"))
    return [report("Crof", windows)]


SOURCES = [key_source("crof", "Crof", "CROF_API_KEY", "An API key from crof.ai", fetch)]
