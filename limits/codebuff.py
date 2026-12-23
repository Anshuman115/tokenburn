"""Codebuff. Format from CodexBar (MIT)."""
from common import HOME, setting

from .common import (
    LimitError,
    SignInAgain,
    Source,
    amount,
    bearer,
    number,
    optional,
    read_json,
    report,
    request,
    window,
)

SITE = "https://www.codebuff.com"
LOGIN = HOME / ".config/manicode/credentials.json"


def saved_key():
    saved = read_json(LOGIN)
    return (saved.get("default") or {}).get("authToken") or saved.get("authToken")


def parse(credits, subscription):
    used, limit, left = (number(credits.get(key)) for key in ("usage", "quota", "remainingBalance"))
    if used is None and left is None:
        raise LimitError("Codebuff did not report any credits")
    windows = [amount("Credits", used, limit, left, "credits", credits.get("next_quota_reset"))]
    rate = subscription.get("rateLimit") or {}
    if limit := rate.get("weeklyLimit"):
        windows.append(window("Week", 1 - rate["weeklyUsed"] / limit, rate.get("weeklyResetsAt"), 7 * 86400))
    plan = subscription.get("subscription") or {}
    name = plan.get("displayName") or plan.get("tier") or plan.get("scheduledTier") or ""
    return report("Codebuff", windows, subscription.get("email"), str(name).capitalize())


def fetch():
    key = setting("CODEBUFF_API_KEY") or saved_key()
    if not key:
        raise SignInAgain("Run `codebuff login`")
    credits = request(f"{SITE}/api/v1/usage", bearer(key), {"fingerprintId": "tokenburn-usage"})
    return [parse(credits, optional(f"{SITE}/api/user/subscription", bearer(key)))]


SOURCES = [Source("codebuff", "Codebuff", "Signed in with the Codebuff CLI, or CODEBUFF_API_KEY",
                  lambda: bool(setting("CODEBUFF_API_KEY")) or LOGIN.is_file(), fetch)]
