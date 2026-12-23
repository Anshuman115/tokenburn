"""Linkup balance. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.linkup.so/v1/credits/balance", bearer(key))
    return [report("Linkup", [amount("Balance", left=data["balance"], unit="$")])]


SOURCES = [key_source("linkup", "Linkup", "LINKUP_API_KEY", "An API key from the Linkup dashboard", fetch)]
