"""The X API's credits. Format from CodexBar (MIT)."""
from urllib.parse import quote

from .common import LimitError, SignInAgain, amount, cookie, key_source, report, request

SITE = "https://console.x.com/api"


def parse(reply):
    balance = reply["credits"]["balance"] + (reply.get("freeCredits") or {}).get("balance", 0)
    return report("X API", [amount("Credits", left=balance, unit="$")])


def fetch(pasted):
    headers = cookie(pasted)
    cookies = dict(part.strip().split("=", 1) for part in headers["Cookie"].split(";") if "=" in part)
    if not cookies.get("auth_token") or not cookies.get("ct0"):
        raise SignInAgain("Paste a Cookie header of console.x.com that has auth_token and ct0")
    headers["X-CSRF-Token"] = cookies["ct0"]
    try:
        account = request(f"{SITE}/me", headers)["account"]["id"]
    except LimitError as error:
        if error.code == 400:  # What the console answers when the cookie has expired.
            raise SignInAgain("The console.x.com cookie has expired. Paste a new one", 400) from None
        raise
    return [parse(request(f"{SITE}/accounts/{quote(str(account), safe='')}/credits", headers))]


SOURCES = [key_source("xapi", "X API", "XAPI_COOKIE",
                      "The Cookie header of a signed-in console.x.com request, with auth_token and ct0", fetch)]
