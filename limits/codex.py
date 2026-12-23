"""Codex with a ChatGPT login. Format from openusage, CodexBar and codeburn (MIT)."""
import re
from time import time

from common import HOME, epoch, folder

from .common import SignInAgain, Source, amount, bearer, claims, each, number, optional, read_json, report, request, window

BASE = "https://chatgpt.com/backend-api/wham/"


def homes():
    roots = dict.fromkeys([folder("CODEX_HOME", "~/.codex"), HOME / ".codex"])
    return [root for root in roots if (root / "auth.json").is_file()]


def check(home):
    tokens = read_json(home / "auth.json").get("tokens") or {}
    access = tokens.get("access_token")
    if not access:
        raise SignInAgain("Codex is not signed in with ChatGPT. An API key has no plan limits")
    if claims(access).get("exp", time() + 1) <= time():
        raise SignInAgain("The Codex login has expired. Open Codex to renew it")
    identity = claims(tokens.get("id_token"))
    headers = bearer(access)
    if account := tokens.get("account_id") or identity.get("https://api.openai.com/auth", {}).get("chatgpt_account_id"):
        headers["ChatGPT-Account-Id"] = account
    usage = request(BASE + "usage", headers)
    reset_list = None
    if (usage.get("rate_limit_reset_credits") or {}).get("available_count"):  # Only this list says when each expires.
        reset_list = optional(BASE + "rate-limit-reset-credits",
                              {**headers, "OpenAI-Beta": "codex-1", "originator": "Codex Desktop"})
    email = identity.get("email") or identity.get("https://api.openai.com/profile", {}).get("email")
    return [parse(usage, reset_list, email)]


def span(seconds):
    hours = round(seconds / 3600)
    if hours == 168:
        return "Week"
    if 672 <= hours <= 744:
        return "Month"
    if hours == 24:
        return "Day"
    return f"{hours} hours" if hours < 48 else f"{round(hours / 24)} days"


def limits(rate_limit, suffix=""):
    """A window is named by its length: a lone weekly limit can arrive in the 5 hour slot."""
    out = []
    for slot, usual in (("primary_window", 18000), ("secondary_window", 604800)):
        one = (rate_limit or {}).get(slot)
        if not one or one.get("used_percent") is None:
            continue
        seconds = one.get("limit_window_seconds") or usual
        resets = one.get("reset_at")
        if resets is None and one.get("reset_after_seconds") is not None:
            resets = time() + one["reset_after_seconds"]
        out.append(window(span(seconds) + suffix, 1 - one["used_percent"] / 100, resets, seconds))
    return out


def parse(usage, reset_list=None, account=""):
    windows = sorted(limits(usage.get("rate_limit")), key=lambda w: w["duration"])
    for extra in usage.get("additional_rate_limits") or []:
        windows += limits(extra.get("rate_limit"), f", {extra.get('limit_name') or extra.get('metered_feature')}")
    # A workspace's cap on one member's credits. spend_control is where it is today, the others are older places.
    cap = ((usage.get("spend_control") or {}).get("individual_limit") or usage.get("individual_limit")
           or (usage.get("rate_limit") or {}).get("individual_limit") or {})
    limit, used, left_percent = (number(cap.get(key)) for key in ("limit", "used", "remaining_percent"))
    if limit and used is None and left_percent is not None:
        used = limit * (100 - left_percent) / 100
    if limit and used is not None:
        windows.append(amount("Month credits", used, limit, unit="credits", resets_at=cap.get("reset_at") or cap.get("resets_at")))
    credits = usage.get("credits") or {}
    if credits.get("unlimited"):
        windows.append(window("Credits", money="Unlimited"))
    elif credits.get("has_credits", True) and (balance := number(credits.get("balance"))) is not None:
        windows.append(amount("Credits", left=balance, unit="credits"))
    resets = saved_resets(usage.get("rate_limit_reset_credits") or {}, reset_list or {})
    return report("Codex", windows, account, plan(usage.get("plan_type") or ""), "openai-codex", resets)


def saved_resets(counted, listed):
    """When each saved reset expires. The list can be missing or short, and then the rest are only counted."""
    count = listed.get("available_count", counted.get("available_count")) or 0
    expiry = [epoch(c.get("expires_at")) for c in listed.get("credits") or [] if c.get("status") == "available"][:count]
    return [end for end in expiry if end is None or end > time()] + [None] * (count - len(expiry))


def plan(kind):
    """Business plans come with billing details in the name, such as "enterprise_cbp_usage_based"."""
    kind = re.sub(r"^self_serve_|(_cbp)?(_usage_based)?$", "", kind)
    return "Pro Lite" if kind == "prolite" else kind.replace("_", " ").title()


SOURCES = [Source("codex", "Codex", "Signed in with the Codex CLI or app", lambda: bool(homes()),
                  lambda: each(homes(), check))]
