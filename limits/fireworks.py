"""Fireworks spend in the last 30 days. Format from CodexBar and quotio (MIT)."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from common import setting

from .common import LimitError, bearer, key_source, report, request, usd, window

API = "https://api.fireworks.ai/v1/accounts"


def parse(reply, account=""):
    totals = Counter()
    for item in reply.get("lineItems") or []:
        cost = item.get("totalCost") or {}
        if cost.get("currencyCode"):  # Google's Money type: whole units as text, and billionths.
            totals[cost["currencyCode"]] += float(cost.get("units") or 0) + (cost.get("nanos") or 0) / 1e9
    windows = [window("Last 30 days", money=f"{usd(total) if code == 'USD' else f'{total:,.2f} {code}'} spent")
               for code, total in totals.items()]
    return report("Fireworks", windows or [window("Last 30 days", money="No billed usage")], account, logs="fireworks")


def only_account(key):
    reply = request(API, bearer(key))
    accounts = reply.get("accounts") or []
    if len(accounts) != 1 or reply.get("nextPageToken"):
        raise LimitError("Set the account ID, because this key does not have exactly one account")
    return accounts[0]["name"].removeprefix("accounts/")


def fetch(key):
    account, end = setting("FIREWORKS_ACCOUNT_ID") or only_account(key), datetime.now(timezone.utc)
    span = urlencode({"startTime": f"{end - timedelta(30):%Y-%m-%dT%H:%M:%SZ}", "endTime": f"{end:%Y-%m-%dT%H:%M:%SZ}"})
    return [parse(request(f"{API}/{quote(account, safe='')}/billing/summary?{span}", bearer(key)), account)]


SOURCES = [key_source("fireworks", "Fireworks", "FIREWORKS_API_KEY", "An API key from app.fireworks.ai", fetch,
                      optional={"FIREWORKS_ACCOUNT_ID": "Account ID, if the key has several accounts"})]
