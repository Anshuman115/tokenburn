"""ZoomMate credits. Format from CodexBar (MIT)."""
from .common import BROWSER, amount, bearer, cookie, key_source, report, request, window

# ai.zoom.us answers too, but the pasted cookie belongs to this host and must not go to another one.
API = "https://zoommate.zoom.us/ai-computer/api/v1/"


def fetch(pasted):
    headers = {**cookie(pasted), "Origin": "https://zoommate.zoom.us", "Referer": "https://zoommate.zoom.us",
               "User-Agent": BROWSER}
    # The page asks for this short-lived token when it opens. It is used once and not saved.
    login = request(API + "login/?continue=https%3A%2F%2Fzoommate.zoom.us%2F", headers)["data"]
    token = bearer(login["nak"].removeprefix("Bearer "))
    status = request(API + "credits/status", {**headers, **token})["data"]["credit_status"]
    cap = status.get("budget_cap") or 0
    if status.get("is_unlimited") or cap <= 0:
        credits = window("Credits", money="Unlimited")
    else:
        start, end = status.get("cycle_start_date"), status.get("cycle_end_date")
        credits = amount("Credits", status.get("used_credit") or 0, cap, unit="credits", resets_at=end,
                         duration=(end - start) / 1000 if start and end else None)
    return [report("ZoomMate", [credits], (login.get("user_profile") or {}).get("email"))]


SOURCES = [key_source("zoommate", "ZoomMate", "ZOOMMATE_COOKIE",
                      "The Cookie header of a signed-in zoommate.zoom.us request", fetch)]
