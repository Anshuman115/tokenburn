"""Replicate's spend this month. Format from CodexBar (MIT)."""
import json
import re
from time import time
from urllib.parse import quote

from common import epoch

from .common import LimitError, SignInAgain, amount, cookie, key_source, number, optional, report, request

SITE = "https://replicate.com"
PROPS = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)


def find_account(value):
    """The first {"account": {"kind": ..., "username": ...}} at any depth, or None."""
    if isinstance(value, dict):
        account = value.get("account")
        if isinstance(account, dict) and account.get("kind") in ("user", "organization") and account.get("username"):
            return account
        value = list(value.values())
    if isinstance(value, list):
        return next((found for item in value if (found := find_account(item))), None)
    return None


def account_of(html):
    """Whose bill this is, from the data inside the billing page. There is no API for it."""
    for attributes, body in PROPS.findall(html):
        if "react-component-props" not in attributes:
            continue
        try:
            account = find_account(json.loads(body))
        except ValueError:
            continue
        if account:
            return account
    if re.search(r"<title>\s*Sign in\s*\|\s*Replicate", html, re.I):
        raise SignInAgain("The Replicate cookie has expired. Paste a new one")
    raise LimitError("Replicate's billing page was not in a known form")


def parse(name, invoices, credit, now):
    month = next((i for i in invoices if i["type"] == "monthly-usage"
                  and (not i.get("ended_before") or epoch(i["ended_before"]) > now)), None)
    if not month:
        raise LimitError("Replicate has no bill for this month yet")
    windows = [amount("This month", used=number(month["total_cost_before_adjustments"]), unit="$")]
    if credit is not None:
        windows.append(amount("Credit", left=credit, unit="$"))
    return report("Replicate", windows, name)


def fetch(pasted):
    headers = cookie(pasted, "sessionid")
    html = request(f"{SITE}/account/billing", {**headers, "Accept": "text/html"}, read=lambda reply: reply.read().decode())
    account = account_of(html)
    root = f"{SITE}/api/{account['kind']}s/{quote(account['username'], safe='')}"
    invoices = request(f"{root}/invoices", headers)["invoices"]
    credit = number(optional(f"{root}/unused-credit", headers, timeout=5).get("unused_credit"))
    return [parse(account["username"], invoices, credit, time())]


SOURCES = [key_source("replicate", "Replicate", "REPLICATE_COOKIE",
                      "The Cookie header of a replicate.com/account/billing request, with sessionid", fetch)]
