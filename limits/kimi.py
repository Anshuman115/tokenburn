"""Kimi coding plan. Format from CodexBar, token-monitor and tokscale (MIT)."""
from time import time

from common import HOME, epoch, folder, setting

from .common import LimitError, SignInAgain, Source, bearer, key_source, number, read_json, report, request, window

UNITS = {"TIME_UNIT_MINUTE": 60, "TIME_UNIT_HOUR": 3600, "TIME_UNIT_DAY": 86400}
NAMES = {18000: "5 hours", 604800: "Week"}
PLANS = {"LEVEL_FREE": "Adagio", "LEVEL_TRIAL": "Andante", "LEVEL_BASIC": "Moderato", "LEVEL_INTERMEDIATE": "Allegretto",
         "LEVEL_ADVANCED": "Allegro"}


def credential_files():
    """Newest first. ~/.kimi is the older CLI's folder."""
    found = [*(folder("KIMI_CODE_HOME", HOME / ".kimi-code") / "credentials").glob("kimi-code*.json"),
             *(HOME / ".kimi/credentials").glob("kimi-code.json")]
    return sorted(found, key=lambda path: path.stat().st_mtime, reverse=True)


def counted(detail, duration):
    """A window from request counts, or None. used can go over the limit. remaining is only valid within it."""
    limit, used, left = (number(detail.get(key)) for key in ("limit", "used", "remaining"))
    if not limit:
        return None
    if used is None:
        if left is None or not 0 <= left <= limit:
            return None
        used = limit - left
    name = NAMES.get(duration) or (f"{duration / 3600:g} hours" if duration else "Rate limit")
    resets_at = next((detail[key] for key in ("resetTime", "resetAt", "reset_at") if detail.get(key)), None)
    return window(name, 1 - used / limit, resets_at, duration)


def overrides(count, ratio):
    """Kimi can send a ratio of 0 for a window that is used up. The two reset times of one period differ by up to 2 seconds."""
    return (count["left"] < ratio["left"] and count["resetsAt"] and ratio["resetsAt"]
            and abs(count["resetsAt"] - ratio["resetsAt"]) <= 2)


def parse(body):
    windows, pools = {}, body.get("usages") or {}
    for key, name, duration in (("limit_5h", "5 hours", 18000), ("limit_7d", "Week", 604800),
                                ("limit_month_total", "Month", None)):  # limit_month_code is part of the total.
        pool = pools.get(key) or {}
        used = pool.get("used_ratio")
        if used is not None and used >= 0:
            windows[name] = window(name, 1 - used, pool.get("reset_time"), duration)
    counts = [counted(body.get("usage") or {}, 604800)]
    for entry in body.get("limits") or []:
        span = entry.get("window") or {}
        duration = (span.get("duration") or 0) * UNITS.get(span.get("timeUnit"), 0)
        counts.append(counted(entry["detail"], duration or None))
    for count in filter(None, counts):
        ratio = windows.get(count["name"])
        if ratio is None or overrides(count, ratio):
            windows[count["name"]] = count
    if not windows:
        raise LimitError("Kimi returned no limits")
    level = ((body.get("user") or {}).get("membership") or {}).get("level")
    return report("Kimi", sorted(windows.values(), key=lambda w: w["duration"] or float("inf")), plan=PLANS.get(level))


def ask(token, site):
    return parse(request(f"https://api.kimi.{site}/coding/v1/usages", {**bearer(token), "X-Msh-Platform": "kimi_code_cli"}))


def from_cli():
    files = credential_files()
    for path in files:
        saved = read_json(path)
        if saved.get("access_token") and (epoch(saved.get("expires_at")) or 0) > time() + 60:
            return [ask(saved["access_token"], "com")]  # The CLI signs in at kimi.com only.
    raise SignInAgain("Run the Kimi CLI once to renew the login" if files else "Sign in with the Kimi CLI")


def from_key(key):
    return [ask(key, "ai" if setting("KIMI_REGION") == "international" else "com")]


SOURCES = [Source("kimi", "Kimi Code", "Signed in with the Kimi CLI", lambda: bool(credential_files()), from_cli),
           key_source("kimi-key", "Kimi Code (API key)", "KIMI_CODE_API_KEY", "A Kimi Code key from the kimi.com console",
                      from_key, optional={"KIMI_REGION": ("Region", {"": "China (kimi.com)", "international": "International (kimi.ai)"})})]
