"""ai& spend, summed from its request log. Format from CodexBar (MIT)."""
from decimal import Decimal
from urllib.parse import urlencode

from .common import amount, bearer, key_source, report, request, window

PAGES = 10


def fetch(key):
    """Only the first currency seen is counted. After PAGES pages the sum is marked as partial."""
    total, currency, cursor, more = Decimal(0), None, {}, True
    for _ in range(PAGES):
        page = request(f"https://api.aiand.com/logs?{urlencode({'range': '30days', 'limit': 100, **cursor})}", bearer(key))
        for row in page["data"]:
            code = (row.get("currency") or "").upper()
            currency = currency or code
            if code and code == currency and row.get("cost") is not None:
                total += Decimal(row["cost"])
        more, after, after_id = page.get("has_more"), page.get("next_after"), page.get("next_after_id")
        if not more or after is None or after_id is None:
            break
        cursor = {"after": after, "after_id": after_id}
    name = "Last 30 days (partial)" if more else "Last 30 days"
    if not currency:
        return [report("ai&", [window(name, money="No spend")])]
    return [report("ai&", [amount(name, float(total), unit="$" if currency == "USD" else currency)])]


SOURCES = [key_source("aiand", "ai&", "AIAND_API_KEY", "An API key from console.aiand.com", fetch)]
