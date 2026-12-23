"""Tripo credits. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request, window


def fetch(key):
    reply = request("https://openapi.tripo3d.ai/v3/account/balance", bearer(key))
    if reply["code"] != 0:
        raise LimitError("Tripo refused the request")
    # balance is already what can be spent. frozen is a separate reservation.
    balance, frozen = reply["data"]["balance"], reply["data"]["frozen"]
    return [report("Tripo", [amount("Balance", left=round(balance, 2), unit="credits"),
                             window("Reserved", money=f"{frozen:,.2f} credits")])]


SOURCES = [key_source("tripo", "Tripo", "TRIPO_API_KEY", "An API key from platform.tripo3d.ai", fetch)]
