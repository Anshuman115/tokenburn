"""TrustedRouter key limit and spend. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.trustedrouter.com/v1/key", bearer(key))["data"]
    windows = []
    if (limit := data["limit_microdollars"]) is not None:
        # What remains already allows for requests in flight, so it is used in place of the spend.
        left = min(data["limit_remaining_microdollars"], limit)
        windows.append(amount("Key limit", left=left / 1e6, limit=limit / 1e6, unit="$"))
    windows += [amount(name, data[f"usage_{period}_microdollars"] / 1e6, unit="$")
                for name, period in (("Today", "daily"), ("Week", "weekly"), ("Month", "monthly"))]
    return [report("TrustedRouter", windows)]


SOURCES = [key_source("trustedrouter", "TrustedRouter", "TRUSTEDROUTER_API_KEY", "An API key from TrustedRouter", fetch)]
