"""Langdock included usage. Format from CodexBar (MIT)."""
from urllib.parse import quote

from .common import LimitError, RateLimited, SignInAgain, cookie, key_source, report, request, window

URL = ("https://app.langdock.com/api/trpc/usageSettings.getPersonalUsage?batch=1&input="
       + quote('{"0":{"json":null,"meta":{"values":["undefined"],"v":1}}}'))


def fetch(pasted):
    reply, = request(URL, {**cookie(pasted), "Referer": "https://app.langdock.com/settings/account/usage"})
    if "error" in reply:
        code = reply["error"]["json"]["data"]["code"]
        if code == "TOO_MANY_REQUESTS":
            raise RateLimited()
        if code == "UNAUTHORIZED":
            raise SignInAgain("Sign in to Langdock and paste a fresh cookie")
        raise LimitError("Langdock refused the personal usage request")
    data = reply["result"]["data"]["json"]
    plan = data.get("planUsage")
    if data.get("hasIncludedUsageLimits") is False or not plan:
        return [report("Langdock", [window("Usage", money="No included usage limits")])]
    windows = [window("Week", 1 - plan["weeklyUsagePercent"] / 100, plan.get("weeklyResetsAt"), 604800)]
    if plan["sessionUsageLimitsEnabled"]:
        windows.insert(0, window("5 hours", 1 - plan["sessionUsagePercent"] / 100, plan.get("sessionResetsAt"), 18000))
    return [report("Langdock", windows)]


SOURCES = [key_source("langdock", "Langdock", "LANGDOCK_COOKIE",
                      "The Cookie header, with auth_token, of a signed-in app.langdock.com request", fetch)]
