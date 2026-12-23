"""Claude subscriptions and Claude Platform API cost. Format from CodexBar, codeburn, openusage and clauth (MIT)."""
import getpass
import hashlib
import json
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import time
from urllib.parse import urlencode

from common import HOME, epoch, folder, setting

from .common import (
    LimitError,
    SignInAgain,
    Source,
    amount,
    bearer,
    each,
    key_source,
    keychain,
    read_json,
    report,
    request,
    window,
)

USAGE = "https://api.anthropic.com/api/oauth/usage"
COST = "https://api.anthropic.com/v1/organizations/cost_report"
# Anthropic lists saved resets only for a client that names itself as Claude Code.
AGENT = "claude-cli/2.1.294 (external, cli)"


def homes():
    places = dict.fromkeys([folder("CLAUDE_CONFIG_DIR", "~/.claude"), HOME / ".claude", HOME / ".config/claude"])
    return [home for home in places if home.is_dir()]


def found():
    mac = sys.platform == "darwin"  # There the login is usually in the keychain, with no file.
    return any(mac or (home / ".credentials.json").is_file() for home in homes())


def service(home):
    """The keychain item of a config folder. Claude Code adds a digest of CLAUDE_CONFIG_DIR, exactly as it is written."""
    named = setting("CLAUDE_CONFIG_DIR")
    if not (named and Path(named).expanduser() == home):
        if home == HOME / ".claude":
            return "Claude Code-credentials"
        named = str(home)
    return "Claude Code-credentials-" + hashlib.sha256(unicodedata.normalize("NFC", named).encode()).hexdigest()[:8]


def saved_logins(home):
    """What Claude Code saved for a config folder, in the order it reads it itself. On a Mac an old file can stay behind."""
    if sys.platform == "darwin":
        # Several items can share this name. One of another account can hold only the logins of MCP servers.
        for account in (getpass.getuser(), None):
            if saved := keychain(service(home), account):
                yield json.loads(saved)
    if (path := home / ".credentials.json").is_file():
        yield read_json(path)


def login(home):
    """The first login that still works, or None if there is none at all."""
    expired = False
    for saved in saved_logins(home):
        oauth = saved.get("claudeAiOauth") or {}
        if not oauth.get("accessToken"):  # Signing out leaves an empty one.
            continue
        if not oauth.get("expiresAt") or oauth["expiresAt"] / 1000 > time():
            return oauth
        expired = True
    if expired:
        raise SignInAgain("The Claude login has expired. Open Claude Code to renew it")
    return None


def email(home):
    paths = [home / ".config.json", home / ".claude.json"] + ([HOME / ".claude.json"] if home == HOME / ".claude" else [])
    for path in paths:
        if path.is_file():
            return (read_json(path).get("oauthAccount") or {}).get("emailAddress")


def usage(headers):
    try:
        return request(f"{USAGE}?cedar_ember=1", headers)  # Also lists the saved resets.
    except LimitError as error:
        if error.code not in (400, 403):  # Only these can mean that this account may not ask for the resets.
            raise
        return request(USAGE, headers)


def check(home):
    oauth = login(home)
    if not oauth:
        return []
    headers = {**bearer(oauth["accessToken"]), "anthropic-beta": "oauth-2025-04-20", "User-Agent": AGENT}
    return [parse(usage(headers), email(home), plan(oauth))]


def plan(oauth):
    kind, tier = oauth.get("subscriptionType") or "", oauth.get("rateLimitTier") or ""
    if kind in ("team", "enterprise"):
        return kind.capitalize() + (" Premium" if "max" in tier else "")
    # Since October 2026 "Max 20x" is sold as Ultra and "Max 5x" as Max. The login still has the old names.
    return "Ultra" if "ultra" in tier or tier.endswith("max_20x") else kind.capitalize()


def parse(data, account="", plan=""):
    windows = {}
    for key, name, duration in (("five_hour", "5 hours", 18000), ("seven_day", "Week", 604800),
                                ("seven_day_opus", "Week, Opus", 604800), ("seven_day_sonnet", "Week, Sonnet", 604800)):
        one = data.get(key) or {}
        if one.get("utilization") is not None:
            windows[name] = window(name, 1 - one["utilization"] / 100, one.get("resets_at"), duration)
    # Newer replies list the weekly limit of one model here and leave the seven_day_<model> keys empty.
    for one in data.get("limits") or []:
        model = ((one.get("scope") or {}).get("model") or {}).get("display_name")
        if one.get("kind") == "weekly_scoped" and model and model.lower() != "all models" and one.get("percent") is not None:
            name = f"Week, {model}"
            windows[name] = window(name, 1 - one["percent"] / 100, one.get("resets_at"), 604800)
    return report("Claude", [*windows.values(), *extra_usage(data)], account, plan, "anthropic",
                  saved_resets(data.get("cedar_ember") or {}))


def extra_usage(data):
    """What was paid on top of the plan. Newer replies have it in spend, and Enterprise seats have it only there."""
    spend, older = data.get("spend") or {}, data.get("extra_usage") or {}
    if spend.get("enabled"):
        used, limit = spend["used"]["amount_minor"], (spend.get("limit") or {}).get("amount_minor")
        currency, places = spend["used"].get("currency"), spend["used"].get("exponent")
    elif older.get("is_enabled"):
        used, limit = older.get("used_credits") or 0, older.get("monthly_limit")
        currency, places = older.get("currency"), older.get("decimal_places")
    else:
        return []
    scale, currency = 10 ** (2 if places is None else places), (currency or "USD").upper()
    return [amount("Extra usage", used / scale, limit / scale if limit else None, unit="$" if currency == "USD" else currency)]


def saved_resets(block):
    """When each reset that can still be used expires."""
    out, now = [], time()
    for grant in (block.get("grants") or []) if block.get("eligible") else []:
        start, end = epoch(grant.get("starts_at")), epoch(grant.get("ends_at"))
        if grant.get("paused") is False and (start or 0) <= now and (end is None or end > now):
            out += [end] * (grant.get("resets_left") or 0)
    return out


def platform(key):
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    query = urlencode({"starting_at": today.replace(day=1).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "ending_at": (today + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "bucket_width": "1d", "limit": 31})
    data = request(f"{COST}?{query}", {"x-api-key": key, "anthropic-version": "2023-06-01"})
    return [platform_report(data, now)]


def platform_report(data, now):
    spent = sum(float(r["amount"]) for bucket in data["data"] for r in bucket["results"]) / 100  # amount is in cents
    next_month = (now.replace(day=1) + timedelta(days=32)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return report("Claude Platform", [window("Month", None, next_month.timestamp(), money=f"${spent:,.2f} spent")])


SOURCES = [
    Source("claude", "Claude", "Signed in with Claude Code", found, lambda: each(homes(), check)),
    key_source("claude-platform", "Claude Platform", "ANTHROPIC_ADMIN_KEY",
               "An Admin API key from platform.claude.com, for organisations only", platform),
]
