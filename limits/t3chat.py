"""T3 Chat usage. Format from CodexBar (MIT)."""
import json
from urllib.parse import quote

from .common import BROWSER, LimitError, cookie, key_source, report, request, window

INPUT = quote('{"0":{"json":{"sessionId":null},"meta":{"values":{"sessionId":["undefined"]}}}}')


def fetch(pasted):
    headers = {**cookie(pasted), "User-Agent": BROWSER, "Accept": "*/*", "Origin": "https://t3.chat",
               "Referer": "https://t3.chat/settings/customization", "trpc-accept": "application/jsonl",
               "x-trpc-source": "web-client", "x-trpc-batch": "true", "Sec-Fetch-Site": "same-origin",
               "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
    return [request(f"https://t3.chat/api/trpc/getCustomerData?batch=1&input={INPUT}", headers, timeout=30, read=read)]


def read(reply):
    """The reply is JSON Lines, with the customer somewhere inside one of them."""
    data = next(filter(None, (customer(json.loads(line)) for line in reply if line.strip())), None)
    if not data:
        raise LimitError("T3 Chat sent no usage data")
    month = data.get("usageMonthPercentage")
    if month is None:
        month = data.get("usagePeriodPercentage") or 0
    # A reset of -1 means there is none.
    resets = [at for key in ("usageFourHourNextResetAt", "usageWindowNextResetAt") if (at := data.get(key) or 0) > 0]
    subscription = data.get("subscription") or {}
    plan = (subscription.get("productName") or data.get("subTier") or "").strip()
    return report("T3 Chat", [
        window("4 hours", 1 - (data.get("usageFourHourPercentage") or 0) / 100, resets[0] if resets else None, 14400),
        window("Month", 1 - month / 100, subscription.get("currentPeriodEnd"))], plan=plan.replace("-", " ").title())


def customer(value):
    if isinstance(value, dict):
        if value.keys() & {"usageFourHourPercentage", "usageMonthPercentage"} or {"subscription", "usageBand"} <= value.keys():
            return value
        value = value.values()
    elif not isinstance(value, list):
        return None
    return next(filter(None, map(customer, value)), None)


SOURCES = [key_source("t3chat", "T3 Chat", "T3CHAT_COOKIE", "The Cookie header of a signed-in t3.chat request", fetch)]
