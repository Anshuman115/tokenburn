"""TinyApi credits. Format from CodexBar (MIT)."""
from .common import LimitError, amount, cookie, key_source, report, request


def fetch(pasted):
    reply = request("https://tinyapi.rest/api/user/credits", cookie(pasted))
    if not reply["success"]:
        raise LimitError("TinyApi did not give a balance")
    return [report("TinyApi", [amount("Balance", left=round(reply["data"]["totalAvailable"], 2), unit="credits")])]


SOURCES = [key_source("tinyapi", "TinyApi", "TINYAPI_COOKIE", "The Cookie header of a signed-in tinyapi.rest request", fetch)]
