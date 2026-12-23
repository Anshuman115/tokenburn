"""Meshy credits. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.meshy.ai/openapi/v2/balance", bearer(key))
    return [report("Meshy", [amount("Balance", left=data["balance"], unit="credits")])]


SOURCES = [key_source("meshy", "Meshy", "MESHY_API_KEY", "An API key from meshy.ai", fetch)]
