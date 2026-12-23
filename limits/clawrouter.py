"""ClawRouter monthly budget. Format from CodexBar and quotio (MIT)."""
import re
from datetime import datetime, timezone

from .common import address, amount, bearer, key_source, report, request, usd, window


def month_end(key):
    """The first second after a month such as "2026-12". The budget resets then."""
    found = re.search(r"(\d{4})-(\d{2})$", key or "")
    if not found:
        return None
    year, month = int(found[1]), int(found[2])
    return datetime(year + month // 12, month % 12 + 1, 1, tzinfo=timezone.utc).timestamp()


def parse(reply):
    budget, summary = reply["budget"], reply["usage"]["summary"]
    spent, limit, left = (None if budget.get(f"{key}Micros") is None else budget[f"{key}Micros"] / 1e6
                          for key in ("spent", "limit", "remaining"))
    windows = [window("Requests", money=f"{summary['requestCount']:,} requests, {summary['totalTokens']:,} tokens")]
    if spent is not None or left is not None:
        windows.insert(0, amount("Month", spent, limit, left, "$", month_end(budget.get("windowKey"))))
    elif summary.get("actualCostMicros") is not None:
        windows.append(window("Month", money=f"{usd(summary['actualCostMicros'] / 1e6)} spent"))
    return report("ClawRouter", windows)


def fetch(key):
    url = address("CLAWROUTER_URL", "https://clawrouter.openclaw.ai").removesuffix("/v1")
    return [parse(request(f"{url}/v1/usage", bearer(key)))]


SOURCES = [key_source("clawrouter", "ClawRouter", "CLAWROUTER_API_KEY", "A ClawRouter API key", fetch,
                      optional={"CLAWROUTER_URL": "Address, for your own router"})]
