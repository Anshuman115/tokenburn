"""Hark tokens and feature limits. Format from token-monitor (MIT)."""
import re

from .common import BROWSER, SignInAgain, amount, key_source, report, request, window

NAME = "__Secure-hark.session_token"
# The names in the reply end in a superscript digit.
PLANS = {"free": "Hark Pro", "pro": "Hark Pro 2", "scale": "Hark Pro 3", "pro4": "Hark Pro 4"}


def fetch(pasted):
    found = re.search(rf"{re.escape(NAME)}\s*=\s*([^;\s]+)", pasted)
    token = found[1] if found else pasted.strip()
    if not re.fullmatch(r"[\w.%+/-]+={0,2}", token):
        raise SignInAgain(f"The pasted cookie has no {NAME}")
    # The value stays percent-encoded, as the browser sends it.
    return [read(request("https://hark.com/api/billing/summary", {"Cookie": f"{NAME}={token}", "User-Agent": BROWSER}))]


def read(summary):
    plan, meters = summary["plan"], summary["meters"]
    if plan.get("unlimited"):
        windows = [window("Tokens", money="Unlimited")]
    else:
        tokens = meters["harkTokens"]
        rows = [("Day", tokens["dailyUsed"], tokens["dailyLimit"], tokens.get("dailyResetsAt"), 86400),
                ("Month", tokens["poolUsed"], tokens["poolLimit"], tokens.get("poolResetsAt"), None)]
        for row in meters.get("perFeature") or []:
            # Hark's own page does not treat instance meters or other periods as allowances.
            if row.get("meter") == "instances" or row.get("period") not in ("day", "month"):
                continue
            name = "Messages" if row["feature"] == "message" else row["feature"]
            when, duration = ("a day", 86400) if row["period"] == "day" else ("a month", None)
            rows += [(f"{name} {when}", row.get("countUsed"), row.get("countLimit"), row.get("resetsAt"), duration),
                     (f"{name} {when}, tokens", row.get("harkUsed"), row.get("harkLimit"), row.get("resetsAt"), duration)]
        windows = [amount(name, used, limit, resets_at=reset, duration=duration)
                   for name, used, limit, reset, duration in rows if limit]
    topup = summary.get("autoTopup") or {}
    if topup.get("enabled") and (cents := topup.get("spentThisPeriodMinor")):
        windows.append(amount("Top-up", cents / 100, unit="$"))
    return report("Hark", windows, plan=PLANS.get(plan.get("id"), plan.get("name")))


SOURCES = [key_source("hark", "Hark", "HARK_COOKIE", f"The {NAME} cookie from a signed-in hark.com", fetch)]
