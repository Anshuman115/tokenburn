"""Factory (Droid). Format from token-monitor, CodexBar and quotio (MIT)."""
import json
import re
from time import time

from common import HOME, epoch, setting

from .common import LimitError, SignInAgain, Source, amount, bearer, optional, report, request, window

API = "https://api.factory.ai"
FOLDER = HOME / ".factory"
SPANS = (("fiveHour", "5 hours", 5 * 3600), ("weekly", "Week", 7 * 86400), ("monthly", "Month", None))


def saved_key():
    """The key, from the setting, Droid's .env or an old plain login. Droid now encrypts it with AES, which Python lacks."""
    if key := setting("FACTORY_API_KEY"):
        return key
    env, login = FOLDER / ".env", FOLDER / "auth.encrypted"
    if env.is_file() and (key := re.search(r"""^\s*(?:export\s+)?FACTORY_API_KEY\s*=\s*["']?([^\s"'#]+)""",
                                           env.read_text(), re.M)):
        return key[1]
    if login.is_file() and (text := login.read_text()).startswith("{"):  # Plain JSON in spite of its name.
        try:
            return json.loads(text).get("access_token")
        except ValueError:
            return None
    return None


def token_windows(limits, now):
    windows = []
    for pool, prefix in (("standard", ""), ("core", "Core, ")):
        entries = limits.get(pool) or {}
        # The core pool is listed even for an account that never used it.
        if pool == "core" and not any(e and (e.get("usedPercent") or e.get("windowEnd")) for e in entries.values()):
            continue
        for key, name, duration in SPANS:
            entry = entries.get(key) or {}
            if (used := entry.get("usedPercent")) is None:
                continue
            seconds, end = entry.get("secondsRemaining"), epoch(entry.get("windowEnd"))
            if seconds:
                end = now + seconds
            elif end and end <= now:  # The window is over, and its numbers stay until the next use.
                used, end = 0, None
            windows.append(window(f"{prefix}{name}", 1 - used / 100, end, duration))
    return windows


def share_used(used, allowance, ratio):
    """usedRatio is 0 to 1, but 0 to 100 for plans with no allowance. It can also be a stale 0. None if nothing is usable."""
    if ratio is not None and 0 <= ratio <= 1 and not (ratio == 0 and used and allowance):
        return ratio
    if allowance and used is not None:
        return used / allowance
    if not allowance and ratio is not None and 0 <= ratio <= 100:
        return ratio / 100
    return None


def older_windows(usage):
    windows = []
    for key, name in (("standard", "Standard"), ("premium", "Premium")):
        bucket = usage.get(key) or {}
        used, allowance = bucket.get("userTokens"), bucket.get("totalAllowance") or 0
        if allowance > 1e12:  # Factory's way to say "no limit".
            allowance = 0
        share = share_used(used, allowance, bucket.get("usedRatio"))
        if share is not None:
            text = f"{used:,} of {allowance:,} tokens" if allowance and used is not None else None
            windows.append(window(name, 1 - share, usage.get("endDate"), money=text))
    return windows


def parse(windows, me):
    if not windows:
        raise LimitError("Factory did not report any limits")
    subscription = (me.get("organization") or {}).get("subscription") or {}
    plan = ((subscription.get("orbSubscription") or {}).get("plan") or {}).get("name") or subscription.get("factoryTier")
    return report("Factory", windows, (me.get("userProfile") or {}).get("email"), plan)


def fetch():
    key = saved_key()
    if not key:
        raise SignInAgain("Droid's saved login is encrypted, so set FACTORY_API_KEY")
    headers = {**bearer(key), "x-factory-client": "web-app", "Origin": "https://app.factory.ai",
               "Referer": "https://app.factory.ai/"}
    billing = request(f"{API}/api/billing/limits", headers)
    limits = billing.get("limits") or {}
    if billing.get("usesTokenRateLimitsBilling") and limits.get("standard"):
        windows = token_windows(limits, time())
        if (cents := billing.get("extraUsageBalanceCents")) is not None:
            windows.append(amount("Extra usage balance", left=cents / 100, unit="$"))
    else:
        windows = older_windows(request(f"{API}/api/organization/subscription/usage?useCache=true", headers)["usage"])
    return [parse(windows, optional(f"{API}/api/app/auth/me", headers))]


SOURCES = [Source("factory", "Factory (Droid)", "A FACTORY_API_KEY, also from ~/.factory/.env", lambda: bool(saved_key()), fetch)]
