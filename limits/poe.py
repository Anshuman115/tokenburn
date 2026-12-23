"""Poe points. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    reply = request("https://api.poe.com/usage/current_balance", bearer(key))
    return [report("Poe", [amount("Points", left=float(reply["current_point_balance"]), unit="points")])]


SOURCES = [key_source("poe", "Poe", "POE_API_KEY", "An API key from poe.com/api_key", fetch)]
