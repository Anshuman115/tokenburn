"""Chatbox AI license quota. Format from CodexBar (MIT)."""
from time import time

from common import epoch

from .common import LimitError, amount, key_source, report, request, window


def pool(item, used, limit):
    """(used, limit), or None if this license has no such pool."""
    both = item.get(used), item.get(limit)
    return None if None in both or both == (0, 0) else both


def fetch(key):
    # The key goes in the header as it is, with no "Bearer".
    reply = request("https://api.chatboxai.app/api/license/detail/realtime",
                    {"Authorization": key, "Cache-Control": "no-store"})
    if reply.get("error"):
        raise LimitError("Chatbox AI returned an error for this license")
    data, now = reply["data"], time()
    plan, rewards = None, []
    for item in data.get("unified_token_usage_details") or []:
        value, expires = pool(item, "token_usage", "token_limit"), epoch(item.get("expires_at"))
        if item["type"] == "plan":
            plan = value
        elif value and not (expires and expires <= now):
            rewards.append(value)
    credits = [sum(column) for column in zip(*rewards)]
    if data.get("aggregated_reward_details"):
        credits = pool(data["aggregated_reward_details"], "token_usage", "token_limit")
    windows = [amount(name, *value) for name, value in (
        ("Quota", None if plan else pool(data, "unified_token_usage", "unified_token_limit")),  # The total repeats the plan.
        ("Credits", credits),
        ("Top-up credits", pool(data, "expansion_pack_usage", "expansion_pack_limit")),
        ("Image generation", pool(data, "image_used_count", "image_total_quota"))) if value]
    if plan:
        ends, reset = epoch(data.get("token_expire_time") or data.get("expires_at")), epoch(data.get("token_next_refresh_time"))
        if reset and (reset <= now or (ends and ends <= reset)):  # A license that ends first is not filled again.
            reset = None
        active = data.get("status") in (None, "active") and not (ends and ends <= now)
        windows.insert(0, amount("Plan", *plan, resets_at=reset) if active else window("Plan", money="Not active"))
    if not windows:
        raise LimitError("Chatbox AI did not report any quota")
    return [report("Chatbox AI", windows, plan=data.get("name"))]


SOURCES = [key_source("chatbox", "Chatbox AI", "CHATBOX_LICENSE_KEY", "Your Chatbox AI license key", fetch)]
