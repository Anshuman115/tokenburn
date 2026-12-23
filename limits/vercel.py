"""Vercel AI Gateway. Format from CodexBar (MIT)."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from common import setting

from .common import LimitError, amount, bearer, key_source, number, report, request, window


def parse_credits(reply):
    windows = [amount("Credits", left=number(reply["balance"]), unit="$")]
    if token_pass := reply.get("token_pass"):
        month, span = number(token_pass.get("remaining")), token_pass.get("window") or {}
        if limit := number(span.get("limit")):
            left, resets = limit - (number(span.get("used")) or 0), span.get("resets_at")
            if month is not None and month < left:  # The month runs out before the five hours do.
                left, resets = month, token_pass["resets_at"]
            windows.append(window("Token Pass, 5 hours", left / limit, resets, 5 * 3600))
        if month is not None:
            windows.append(amount("Token Pass, month", left=month, unit="$", resets_at=token_pass["resets_at"]))
    return report("Vercel AI Gateway", windows)


def fetch_credits(key):
    return [parse_credits(request("https://ai-gateway.vercel.sh/v1/credits", bearer(key)))]


def period(name, now):
    """(start, end) of a budget's UTC period. (None, None) for one that never starts again."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if name == "daily":
        return day, day + timedelta(1)
    if name == "weekly":
        monday = day - timedelta(day.weekday())
        return monday, monday + timedelta(7)
    if name == "monthly":
        first = day.replace(day=1)
        return first, (first + timedelta(32)).replace(day=1)
    return None, None


def parse_budget(user, budgets, now):
    mine = [b for b in budgets if b["scopeType"] == "user" and b["scopeId"] in (user["id"], f"usr_{user['id']}")
            and b.get("active") and not b.get("archived")]
    if not mine:
        raise LimitError("This Vercel team gave you no AI Gateway budget")
    budget = min(mine, key=lambda b: b.get("source") == "default")  # A personal budget replaces the default one.
    start, end = period(budget.get("refreshPeriod"), now)
    windows = [amount("Personal budget", budget["currentSpend"], budget["limitAmount"], unit="$",
                      resets_at=end and end.timestamp(), duration=end and (end - start).total_seconds())]
    return report("Vercel AI Gateway", windows, user.get("email"))


def fetch_budget(token):
    user = request("https://api.vercel.com/v2/user", bearer(token))["user"]
    budgets, query = [], {"teamId": setting("VERCEL_TEAM_ID"), "scopeType": "user", "limit": 200}
    for _ in range(20):  # Pages. A team with more budgets than this is not expected.
        reply = request(f"https://api.vercel.com/ai-gateway/budgets/list?{urlencode(query)}", bearer(token))
        budgets += reply["budgets"]
        if not reply.get("nextCursor"):
            break
        query["cursor"] = reply["nextCursor"]
    return [parse_budget(user, budgets, datetime.now(timezone.utc))]


SOURCES = [
    key_source("vercel", "Vercel AI Gateway", "AI_GATEWAY_API_KEY", "A team AI Gateway key from vercel.com", fetch_credits),
    key_source("vercel-budget", "Vercel AI Gateway budget", "VERCEL_ACCESS_TOKEN",
               "A Vercel access token from vercel.com/account/tokens", fetch_budget, also={"VERCEL_TEAM_ID": "Team ID"}),
]
