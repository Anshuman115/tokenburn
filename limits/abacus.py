"""Abacus AI compute points. Format from CodexBar (MIT)."""
import re
from calendar import monthrange
from datetime import datetime

from .common import LimitError, SignInAgain, amount, cookie, key_source, optional, report, request

API = "https://apps.abacus.ai/api/"


def fetch(pasted):
    headers = cookie(pasted)
    reply = request(API + "_getOrganizationComputePoints", headers)
    if reply.get("success") is not True:
        # A signed-out session is a normal reply with an error text.
        if re.search("expired|session|login|authenticate|unauthorized|forbidden", str(reply.get("error")).lower()):
            raise SignInAgain("Sign in to apps.abacus.ai and paste a fresh cookie")
        raise LimitError("Abacus AI could not report its compute points")
    total, left = reply["result"]["totalComputePoints"], reply["result"]["computePointsLeft"]
    billing = optional(API + "_getBillingInfo", headers, {}).get("result") or {}
    reset = billing.get("nextBillingDate")
    duration = month_length(datetime.fromisoformat(reset)) if reset else None
    return [report("Abacus AI", [amount("Credits", round(total - left, 1), round(total, 1), unit="credits", resets_at=reset,
                                        duration=duration)], plan=billing.get("currentTier"))]


def month_length(end):
    """Seconds in the billing month that ends then."""
    year, month = (end.year, end.month - 1) if end.month > 1 else (end.year - 1, 12)
    start = end.replace(year=year, month=month, day=min(end.day, monthrange(year, month)[1]))
    return (end - start).total_seconds()


SOURCES = [key_source("abacus", "Abacus AI", "ABACUS_COOKIE", "The Cookie header of a signed-in apps.abacus.ai request",
                      fetch)]
