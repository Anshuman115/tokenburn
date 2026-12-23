"""Raycast AI credits. Format from CodexBar (MIT)."""
from .common import BROWSER, LimitError, SignInAgain, amount, cookie, key_source, number, report, request

PLANS = {"pro": "Pro", "pro_plus": "Pro+", "max": "Max"}


def parse(reply):
    left = number(reply.get("remaining_balance_credits"))
    if left is None:
        raise LimitError("Raycast did not report a credit balance")
    month = amount("Month", limit=number(reply.get("total_balance_credits")), left=left, unit="credits",
                   resets_at=reply.get("next_credits_at"))
    tier = (reply.get("funding_subscription") or {}).get("tier")
    return report("Raycast", [month], plan=PLANS.get(tier, tier))


def fetch(pasted):
    # Only the two cookies the endpoint needs are sent.
    parts = [part.strip() for part in cookie(pasted, "__raycast_session")["Cookie"].split(";")]
    needed = [part for part in parts if part.startswith(("__raycast_session=", "csrf_token="))]
    if not any(part.startswith("__raycast_session=") for part in needed):
        raise SignInAgain("Paste a Cookie header that has __raycast_session")
    headers = {"Cookie": "; ".join(needed), "User-Agent": BROWSER, "Origin": "https://www.raycast.com",
               "Referer": "https://www.raycast.com/settings"}
    return [parse(request("https://www.raycast.com/frontend_api/current_user/ai_credits", headers))]


SOURCES = [key_source("raycast", "Raycast", "RAYCAST_COOKIE",
                      "The Cookie header of a www.raycast.com/settings request, with __raycast_session", fetch)]
