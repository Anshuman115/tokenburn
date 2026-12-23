"""abliteration.ai credits, in dollars. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.abliteration.ai/v1/credits", bearer(key))["data"]
    return [report("abliteration.ai", [amount("Credits", data["total_usage"], data["total_credits"], unit="$")])]


SOURCES = [key_source("abliteration", "abliteration.ai", "ABLITERATION_API_KEY", "An abliteration.ai API key", fetch)]
