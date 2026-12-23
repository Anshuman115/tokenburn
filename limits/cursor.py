"""Cursor. Format from codeburn, CodexBar and openusage (MIT)."""
import re
from time import time
from urllib.parse import quote

from common import epoch

from .common import (
    LimitError,
    SignInAgain,
    Source,
    amount,
    claims,
    cookie,
    key_source,
    optional,
    report,
    request,
    window,
)
from .vscode import state_file, state_value

SITE = "https://cursor.com/api"
COOKIE = "WorkosCursorSessionToken"


def app_token():
    """The access token the Cursor app saved. The app renews it."""
    token = (state_value("Cursor", "cursorAuth/accessToken") or "").strip()
    if not token:
        raise SignInAgain("Sign in to the Cursor app")
    if token.startswith("cursor-safe-storage:"):  # Since 3.27 on a Mac. It needs AES, which Python does not include.
        raise LimitError("Cursor encrypted its saved login, which tokenburn cannot open")
    if claims(token).get("exp", 0) <= time():
        raise SignInAgain("The Cursor login has expired. Open Cursor to renew it")
    return token


def from_app():
    token = app_token()
    user = claims(token)["sub"].split("|")[-1]
    return fetch(f"{user}%3A%3A{token}")


def fetch(pasted):
    headers = cookie(pasted, COOKIE)
    summary = request(f"{SITE}/usage-summary", headers)
    email = optional(f"{SITE}/auth/me", headers).get("email")
    user = re.search(rf"{COOKIE}=([^;]+?)(?:%3A%3A|::)", headers["Cookie"])
    requests = optional(f"{SITE}/usage?user={quote(user[1], safe='')}", headers) if user else {}
    return [parse(summary, requests, email)]


def share_used(bucket):
    """None if the bucket has no limit."""
    if bucket and bucket.get("limit") and bucket.get("used") is not None:
        return bucket["used"] / bucket["limit"]
    return None


def percentages(mine, team, unlimited):
    """(name, share used) of each meter. The two pools are not averaged, because either one can run out first."""
    plan = mine.get("plan") or {}
    meters = [(name, plan[key] / 100) for key, name in (
        ("totalPercentUsed", "Month"), ("autoPercentUsed", "Month, Auto"), ("apiPercentUsed", "Month, API"))
        if plan.get(key) is not None]
    if meters:
        return meters
    # Team seats and older replies give amounts instead.
    for bucket in (plan, mine.get("overall"), team.get("pooled")):
        if (used := share_used(bucket)) is not None:
            return [("Month", used)]
    return [("Month", 0)] if unlimited else []


def parse(summary, requests, account):
    start, end = epoch(summary.get("billingCycleStart")), epoch(summary.get("billingCycleEnd"))
    duration = end - start if start and end else None
    mine, team = summary.get("individualUsage") or {}, summary.get("teamUsage") or {}
    old_plan = requests.get("gpt-4") or {}
    if limit := old_plan.get("maxRequestUsage"):  # Older plans count requests, and their percentages do not mean them.
        used = old_plan.get("numRequestsTotal", old_plan.get("numRequests")) or 0
        windows = [amount("Month", used, limit, unit="requests", resets_at=end, duration=duration)]
    else:
        windows = [window(name, 1 - used, end, duration)
                   for name, used in percentages(mine, team, summary.get("isUnlimited"))]
    # Money is in cents. A team seat can have only the team's on-demand budget.
    for name, bucket in (("On-demand", mine.get("onDemand")), ("Team on-demand", team.get("onDemand"))):
        if not bucket or bucket.get("enabled") is False:
            continue
        used, limit = bucket.get("used") or 0, bucket.get("limit") or 0
        if used or limit:
            windows.append(amount(name, used / 100, limit / 100, unit="$", resets_at=end, duration=duration))
    if not windows:
        raise LimitError("Cursor's answer was not in a known form")
    return report("Cursor", windows, account, (summary.get("membershipType") or "").replace("_", " ").capitalize(), "cursor")


SOURCES = [
    Source("cursor", "Cursor", "Signed in with the Cursor app. Cursor 3.27 or later on a Mac encrypts its login, so use "
           "the browser cookie for it", lambda: state_file("Cursor").is_file(), from_app),
    key_source("cursor-cookie", "Cursor (browser cookie)", "CURSOR_COOKIE",
               "The WorkosCursorSessionToken cookie of a signed-in cursor.com", fetch),
]
