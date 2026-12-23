"""xKiro's daily free tokens. Format from CodexBar (MIT)."""
from time import time

from .common import bearer, key_source, report, request, window


def parse(reply, now):
    free = reply["free_tokens"]
    used, limit = free["used_today"], free.get("limit_per_day")
    if limit is None:
        left, text = None, f"{used:,} tokens used"
    else:  # A limit of 0 is an account whose free tokens were taken away.
        left, text = 1 - used / limit if limit else 0, f"{used:,} of {limit:,} tokens"
    midnight = (now // 86400 + 1) * 86400  # The free tokens start again at 00:00 UTC.
    return report("xKiro", [window("Day", left, midnight, 86400, text)], (reply.get("user") or {}).get("email"),
                  reply.get("plan") or "Pay as you go")


def fetch(key):
    return [parse(request("https://api.xkiro.com/v1/usage", bearer(key)), time())]


SOURCES = [key_source("xkiro", "xKiro", "XKIRO_API_KEY", "An API key from xkiro.com", fetch)]
