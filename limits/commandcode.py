"""Command Code. Format from CodexBar and codeburn (MIT)."""
from common import HOME, setting

from .common import SignInAgain, Source, amount, bearer, number, optional, read_json, report, request, window

API = "https://api.commandcode.ai/alpha/billing"
LOGIN = HOME / ".commandcode/auth.json"
# (name, monthly credits in dollars), for replies without monthlyCreditsGranted.
PLANS = {"individual-go": ("Go", 10), "individual-go-v1": ("Go", 10), "individual-goat": ("GOAT", 70),
         "individual-pro": ("Pro", 30), "individual-pro-v1": ("Pro", 80), "individual-max": ("Max", 150),
         "individual-ultra": ("Ultra", 300), "individual-provider": ("Provider", 15), "teams-pro": ("Teams Pro", 40)}


def parse(reply, subscription):
    credits, limits = reply["credits"], reply.get("windowLimits") or {}
    windows = []
    for key, name, duration in (("fiveHour", "5 hours", 5 * 3600), ("weekly", "Week", 7 * 86400)):
        limit = limits.get(key) or {}
        if cap := number(limit.get("cap")):
            resets = limit.get("resetAt") or None  # 0 means the window has not started.
            windows.append(window(name, 1 - (number(limit.get("used")) or 0) / cap, resets, duration))
    plan = subscription.get("planId") or ""
    name, granted = PLANS.get(plan, (plan, None))
    granted = number(credits.get("monthlyCreditsGranted")) or granted
    left = number(credits["monthlyCredits"])
    if subscription.get("status") == "active" and granted:
        # Credits kept from an earlier plan can be more than this month's grant.
        windows.append(amount("Month", limit=max(granted, left), left=left, unit="$",
                              resets_at=subscription.get("currentPeriodEnd")))
    else:
        windows.append(amount("Month", left=left, unit="$"))
    for key, pool in (("purchasedCredits", "Purchased credits"), ("freeCredits", "Free credits")):
        if balance := number(credits.get(key)):
            windows.append(amount(pool, left=balance, unit="$"))
    return report("Command Code", windows, plan=name)


def fetch():
    key = setting("COMMAND_CODE_API_KEY") or read_json(LOGIN).get("apiKey")
    if not key:
        raise SignInAgain("Sign in with Command Code")
    credits = request(f"{API}/credits", bearer(key))
    # data is null on the free plan.
    return [parse(credits, optional(f"{API}/subscriptions", bearer(key)).get("data") or {})]


SOURCES = [Source("commandcode", "Command Code", "Signed in with Command Code, or COMMAND_CODE_API_KEY",
                  lambda: bool(setting("COMMAND_CODE_API_KEY")) or LOGIN.is_file(), fetch)]
