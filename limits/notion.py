"""Notion AI allowances and credits. Format from CodexBar (MIT)."""
import re
from time import time

from common import setting

from .common import BROWSER, LimitError, amount, cookie, key_source, optional, report, request, window

API = "https://app.notion.com/api/v3/"
UNITS = {"m": ("minutes", 60), "h": ("hours", 3600), "d": ("days", 86400), "w": ("weeks", 604800)}


def fetch(pasted):
    headers = {**cookie(pasted, "token_v2"), "Origin": "https://app.notion.com", "Referer": "https://app.notion.com/",
               "User-Agent": BROWSER}
    email, workspace = choose(request(API + "getSpaces", headers, {}), setting("NOTION_WORKSPACE_ID", ""))
    ask = {"spaceId": workspace["id"]}
    usage = request(API + "getCreditRateLimitStatus", headers, ask)
    windows = allowances(usage) or older_windows(usage)
    if not windows:
        raise LimitError("Notion AI allowances are not tracked for this workspace")
    premium = optional(API + "getAIUsageEligibilityV2", headers, ask).get("premiumCredits") or {}
    if (balance := premium.get("totalCreditBalance")) is not None:
        windows.append(amount("Notion Credits", left=balance, unit="credits"))
    return [report("Notion AI", windows, email, (workspace.get("subscription_tier") or "").capitalize())]


def unwrap(record):
    """Records are wrapped in "value" once or twice."""
    inner = record.get("value", record)
    return inner.get("value", inner)


def choose(spaces, preferred):
    """(account email, workspace): the one asked for, else the first that pays for AI, else the first."""
    users = [id for id, space in spaces.items() if id in space.get("notion_user", {})]
    if not users and len(spaces) == 1:
        users = list(spaces)
    if len(users) != 1:
        raise LimitError("Notion did not name a single user")
    mine = spaces[users[0]]
    found = [{"id": id, **unwrap(record)} for id, record in sorted(mine.get("space", {}).items())]
    if not found:
        raise LimitError("No Notion workspace found")
    wanted = [w for w in found if w["id"].replace("-", "") == preferred.strip().replace("-", "").lower()]
    paid = [w for w in found if w.get("subscription_tier") in ("business", "enterprise")]
    return unwrap(mine.get("notion_user", {}).get(users[0], {})).get("email"), (wanted or paid or found)[0]


def allowances(usage):
    """Each person's own credits. They count even when the top-level status, which is for the older limit, is not_applicable."""
    windows = []
    for bucket, name in (("auto", "Standard"), ("flex", "Select")):
        found = [a for a in usage.get("allowances") or []
                 if a.get("bucketId") == bucket and a.get("cadence") == "billing_period" and a.get("state") == "resolved"]
        if len(found) != 1 or not found[0].get("limit"):
            continue
        start, end = found[0].get("periodStartMs"), found[0].get("periodEndMs")
        duration = (end - start) / 1000 if start and end else None
        credits = found[0].get("credits") or {}
        if credits.get("limit"):  # More exact than the percentage beside it.
            windows.append(amount(name, round(credits["used"], 1), credits["limit"], unit="credits", resets_at=end,
                                  duration=duration))
        else:
            windows.append(window(name, 1 - found[0]["used"] / found[0]["limit"], end, duration))
    return windows


def older_windows(usage):
    known = any(a.get("bucketId") in ("auto", "flex") for a in usage.get("allowances") or [])
    if usage.get("status") == "not_applicable" and not known:
        return []
    rolling, month, windows = usage.get("window") or {}, usage.get("billingPeriodWindow") or {}, []
    if rolling.get("limit"):
        name, duration, resets = "Current", None, usage.get("resetsInSeconds")
        if span := re.fullmatch(r"([1-9]\d*)([mhdw])", rolling.get("window") or ""):
            word, seconds = UNITS[span[2]]
            name, duration = f"{span[1]} {word}", int(span[1]) * seconds
        windows.append(window(name, 1 - rolling["used"] / rolling["limit"],
                              None if resets is None else time() + resets, duration))
    if month.get("limit"):
        windows.append(window("Month", 1 - month["used"] / month["limit"], month.get("periodEndMs")))
    return windows


SOURCES = [key_source("notion", "Notion AI", "NOTION_COOKIE", "The token_v2 cookie from a signed-in Notion", fetch,
                      optional={"NOTION_WORKSPACE_ID": "Workspace ID, if you have more than one"})]
