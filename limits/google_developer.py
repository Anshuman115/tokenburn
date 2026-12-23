"""The monthly Cloud credit of Google AI Pro and Ultra, from the Google Developer Program page. Format from CodexBar (MIT)."""
import json
import re
from datetime import date
from time import time
from urllib.parse import urlencode

from .common import LimitError, SignInAgain, amount, cookie, key_source, report, request, window

SITE = "https://me.developers.google.com"
CREDIT = 19  # The benefit type of the monthly Gen AI and Cloud credit.


def text(reply):
    return reply.read().decode()


def page_value(html, key):
    value = re.search(rf'"{key}":("(?:[^"\\]|\\.)*")', html)
    return json.loads(value[1]) if value else None


def benefits(headers, user):
    """(email, benefits) of one Google account in the cookie, or None if there is no such account."""
    try:
        html = request(f"{SITE}/benefits?authuser={user}", {**headers, "Accept": "text/html"}, read=text)
        token, email = page_value(html, "SNlM0e"), page_value(html, "oPEP7c")
        if not token or not email:
            return None
        form = urlencode({"f.req": json.dumps([[["Ro0AYc", "[]", None, "generic"]]]), "at": token}).encode()
        reply = request(f"{SITE}/_/GoogleDeveloperProfile/data/batchexecute?rpcids=Ro0AYc&source-path=%2Fbenefits&hl=en"
                        f"&authuser={user}&rt=c", {**headers, "Origin": SITE, "Referer": f"{SITE}/benefits"}, form, read=text)
    except LimitError as error:
        if error.code in (301, 302, 303, 307, 308, 401, 403):  # Google sends a signed-out visitor to another site.
            return None
        raise
    return email, answer(reply)


def answer(reply):
    """The benefits in a batchexecute reply, which mixes lines of JSON with lines that only give a length."""
    entries = [entry for line in reply.splitlines() if line.startswith("[") for entry in json.loads(line)]
    result = next((entry for entry in entries if entry[:2] == ["wrb.fr", "Ro0AYc"]), None)
    if not result:
        raise LimitError("Google's answer was not in a known form")
    return at(json.loads(result[2]), 0) or [] if isinstance(at(result, 2), str) else []


def at(items, index):
    """Google leaves out the empty tail of a list."""
    return items[index] if items and index < len(items) else None


def value(money):
    """Google's money is [currency, units, nanos]."""
    return (at(money, 1) or 0) + (at(money, 2) or 0) / 1e9


def fetch(pasted):
    headers, seen, waiting = cookie(pasted), set(), None
    for user in range(8):  # One cookie can hold several Google accounts, and any one may have the credit.
        account = benefits(headers, user)
        if not account or account[0] in seen:
            break
        email, items = account
        seen.add(email)
        credit = parse(items)
        if credit and credit["left"] is not None:
            return [report("Google Developer Program", [credit], email)]
        if credit and not waiting:
            waiting = report("Google Developer Program", [credit], email)
    if waiting:
        return [waiting]
    if seen:
        raise LimitError("No Google Developer Program credit on this account")
    raise SignInAgain("The Google cookie has expired. Paste a new one")


def parse(items):
    """One window for all the credits, or None if there are none."""
    total = left = 0
    currency = expires = waiting = None
    for offer in (at(item, 9) for item in items if at(item, 0) == CREDIT):
        granted, remaining = at(at(offer, 6), 0), at(at(offer, 6), 1)
        if remaining is None:
            waiting = window("Cloud credit", money="Not applied to a billing account")
            continue
        end = at(at(offer, 1), 0)
        if end and end <= time():
            continue
        currency = granted[0]
        total += value(granted)
        left += max(0, value(remaining))
        if end and value(remaining) > 0:
            expires = min(end, expires or end)
    if not total:
        return waiting
    credit = amount("Cloud credit", left=left, limit=total, unit="$" if currency == "USD" else currency)
    if expires:
        credit["money"] += f", expires {date.fromtimestamp(expires)}"
    return credit


SOURCES = [key_source("google-developer", "Google Developer Program", "GOOGLE_DEVELOPER_COOKIE",
                      "The Cookie header of a signed-in me.developers.google.com/benefits request", fetch)]
