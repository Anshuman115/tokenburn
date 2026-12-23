"""Atlas Cloud balance. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.atlascloud.ai/public/v1/balance", bearer(key))
    available = data["available"]
    if data.get("scope") != "account" or available["currency"] != "usd":
        raise LimitError("Atlas Cloud did not return a USD account balance")
    return [report("Atlas Cloud", [amount("Balance", left=float(available["value"]), unit="$")])]


SOURCES = [key_source("atlascloud", "Atlas Cloud", "ATLASCLOUD_API_KEY", "An Atlas Cloud API key", fetch)]
