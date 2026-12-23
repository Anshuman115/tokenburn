"""What every limit check returns.

A module in this folder defines SOURCES, a list of Source(id, name, login, found, fetch):
  id     short and stable, such as "copilot". It is what the settings file stores.
  name   the subscription's own name, shown to people
  login  one sentence that says where the login comes from, such as "Signed in with the Copilot CLI" or, for a key
         the person must give, needs("OPENROUTER_API_KEY", "...where to get it"). Most of those are a key_source().
  found  returns True if that login is on this machine. It may look for files and settings, but must not open a
         keychain, use the network or run a program.
  fetch  returns a list of reports, one for each account, made with report()
  every  seconds to keep an answer, if five minutes is too often for this provider
fetch may read the login another tool saved, but must never change it, renew it or log it. Renewing would sign the
other tool out. If the login has expired, raise SignInAgain. Never call anything that spends quota or changes the account.
"""
import base64
import io
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from time import time
from typing import NamedTuple
from urllib.parse import urlsplit

from common import HOME, epoch, setting

# For websites that refuse a caller that does not look like a browser.
BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/143.0.0.0 Safari/537.36")
LOCAL = ("localhost", "127.0.0.1", "::1")
LARGEST = 16 << 20  # Bytes in an answer. Real ones are far smaller.


class Source(NamedTuple):
    id: str
    name: str
    login: str | dict
    found: Callable[[], bool]
    fetch: Callable[[], list]
    every: int = 300  # Claude allows about 30 checks an hour for each account, shared by all tools.


class LimitError(Exception):
    """The message is shown to the person, so say what happened in plain words, with no secrets. code is the HTTP status."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class SignInAgain(LimitError):
    pass


class RateLimited(LimitError):
    def __init__(self, wait=None):
        super().__init__("The provider asked for a pause", 429)
        self.wait = wait


def needs(name, help, also=None, optional=None):
    """What the person must give: one key, and where to get it. also and optional are {SETTING: label} for further fields.

    A setting with fixed values has (label, {value: text}) in place of the label. The value "" is the usual one.
    """
    kind = {"COOKIE": "Cookie", "TOKEN": "Token", "URL": "Address"}.get(name.rsplit("_", 1)[-1], "Key")
    return {"help": help, "settings": [*(field(n, label, False) for n, label in {name: kind, **(also or {})}.items()),
                                       *(field(n, label, True) for n, label in (optional or {}).items())]}


def field(name, label, optional):
    label, choices = (label, {}) if isinstance(label, str) else label
    return {"name": name, "label": label, "optional": optional, "secret": name.endswith(("KEY", "TOKEN", "COOKIE")),
            "choices": [{"value": value, "text": text} for value, text in choices.items()]}


def key_source(id, name, setting_name, help, fetch, also=None, optional=None, **more):
    """A source whose login is a key the person gives. fetch is called with that key, and reads the others itself."""
    return Source(id, name, needs(setting_name, help, also, optional),
                  lambda: all(map(setting, (setting_name, *(also or {})))), lambda: fetch(setting(setting_name)), **more)


def window(name, left=None, resets_at=None, duration=None, money=None):
    """One limit.

    name       "5 hours", "Week", "Month", or the provider's own words. Add the model if the limit is for one model.
    left       the share left, from 0 to 1, or None for a balance that has no limit
    resets_at  when it starts again, as epoch() takes it, or None
    duration   length in seconds, or None if it is not known
    money      text to show in place of the percentage, such as "$12.40 left" or "310 of 500 requests"
    """
    return {"name": name, "left": None if left is None else max(0, min(1, left)), "resetsAt": epoch(resets_at),
            "duration": duration, "money": money}


def report(provider, windows, account="", plan="", logs=None, resets=(), fetched_at=None, problem=""):
    """One account.

    account  an email or name, not a secret
    logs     the provider name in the usage rows, so today's cost can be shown beside the limit, or None
    resets   when each saved reset expires, or None for one that does not
    problem  why there is no newer answer, if a tool passes on an old one
    """
    expiry = sorted((epoch(r) for r in resets), key=lambda at: at or float("inf"))
    return {"provider": provider, "account": account or "", "plan": plan or "", "logs": logs, "windows": windows,
            "resets": [{"expiresAt": at} for at in expiry], "fetchedAt": epoch(fetched_at) or time(), "problem": problem}


def amount(name, used=None, limit=None, left=None, unit="", resets_at=None, duration=None):
    """A window from any two of used, limit and left, or from used or left alone. unit is "$" or a word, such as "credits"."""
    if limit is None and used is not None and left is not None:
        limit = used + left
    if used is None and limit is not None and left is not None:
        used = limit - left

    def say(value, unit=unit):
        return usd(value) if unit == "$" else f"{f'{value:,.2f}'.removesuffix('.00')} {unit}".strip()

    if used is not None and limit:
        text = f"{say(used, unit if unit == '$' else '')} of {say(limit)}"
        return window(name, 1 - used / limit, resets_at, duration, text)
    text = f"{say(used)} used" if left is None else f"{say(left)} left"
    return window(name, None, resets_at, duration, text)


def usd(value):
    return f"{'-' if value < 0 else ''}${abs(value):,.2f}"


def number(value):
    """Some providers send amounts as text, such as "$1,500". None if it is not a number."""
    if isinstance(value, str):
        try:
            return float(re.sub(r"[$,%\s]", "", value))
        except ValueError:
            return None
    return value if isinstance(value, int | float) else None


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


def cookie(value, name=None):
    """A pasted Cookie header. name is the one cookie that matters, if its bare value may be pasted instead."""
    value = re.sub(r"^cookie\s*:", "", value.strip(), flags=re.I).strip()
    return {"Cookie": f"{name}={value}" if name and "=" not in value else value}


def address(name, default=None):
    """The address a person gave for their own server. A login goes over plain HTTP only to this computer."""
    url = (setting(name) or default or "").rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL):
        raise LimitError(f"{name} must be an https address")
    return url


def claims(token):
    """What a JWT says about itself. Empty if it is not one."""
    try:
        return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    except (AttributeError, IndexError, ValueError):
        return {}


def read_reply(reply):
    text = reply.read()
    if text.lstrip().startswith(b"<"):  # Websites answer a signed-out caller with their login page.
        raise SignInAgain("The answer was a web page. Sign in again, or check the address if you gave one")
    return json.loads(text)


class Reply(io.BytesIO):
    """A whole answer in memory, with its headers."""
    headers = {}


def request(url, headers=None, body=None, method=None, timeout=15, read=read_reply):
    """Ask a provider over HTTPS. body is sent as JSON, or as it is if it is bytes.

    read gets the reply, which has .read() and .headers, and returns the result. It is JSON unless you say otherwise.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL):
        raise LimitError("Logins are only sent over HTTPS")
    data = body if isinstance(body, bytes | None) else json.dumps(body).encode()
    ask = urllib.request.Request(url, data, {"Accept": "application/json", "User-Agent": "tokenburn", **(headers or {})},
                                 method=method)
    if data is not None and not isinstance(body, bytes):
        ask.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(ask, timeout=timeout) as answer:
            reply = Reply(answer.read(LARGEST + 1))
            reply.headers = answer.headers
        if len(reply.getbuffer()) > LARGEST:
            raise LimitError("The provider's answer was far too long")
        return read(reply)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 429:
            raise RateLimited(retry_after(error.headers.get("Retry-After"))) from None
        if error.code in (401, 403):
            raise SignInAgain("The login was refused. Sign in again", error.code) from None
        raise LimitError(f"The provider answered with error {error.code}", error.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        raise LimitError("The provider could not be reached") from None
    except ValueError:
        raise LimitError("The provider's answer was not in a known form") from None


def optional(*args, **more):
    """request(), for a detail the check can do without. {} if it cannot be read."""
    try:
        return request(*args, **more)
    except RateLimited:
        raise
    except LimitError:
        return {}


def each(accounts, check):
    """Check every account of one tool. One that fails does not hide the others, and one found twice is shown once."""
    reports, failure = [], None
    for account in accounts:
        try:
            reports += check(account)
        except RateLimited:
            raise
        except LimitError as error:
            failure = failure or error
    if not reports:
        raise failure or SignInAgain("Not signed in on this computer")
    once = {}
    for r in reports:
        same = r["account"], r["plan"], tuple((w["name"], w["left"], w["money"]) for w in r["windows"])
        once[same if r["account"] else id(r)] = r
    return list(once.values())


class SameHost(urllib.request.HTTPRedirectHandler):
    """A redirect to another site must not take the login with it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and (new.host, new.type) != (req.host, req.type):
            raise SignInAgain("The provider sent the request to another site. Sign in again", code)
        return new


# Plain HTTP only goes to this computer, so it must not take the way through a proxy.
PROXIES = {scheme: proxy for scheme, proxy in urllib.request.getproxies().items() if scheme == "https"}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler(PROXIES), SameHost)


def retry_after(value):
    """Seconds, at most a day, from a number or a date."""
    if not value:
        return None
    return min(86400, float(value) if value.isdigit() else max(0, parsedate_to_datetime(value).timestamp() - time()))


def read_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise SignInAgain("Not signed in on this computer") from None


def program(name):
    """The path of a command line tool, or None. The menu bar app has a short PATH, so the usual folders are tried too."""
    return shutil.which(name) or shutil.which(name, path=f"{HOME}/.local/bin:{HOME}/.bun/bin:/opt/homebrew/bin:/usr/local/bin")


def keychain(service, account=None):
    """A login another tool saved in the macOS keychain. macOS asks the person first, and only fetch may call this."""
    if sys.platform != "darwin":
        return None
    ask = ["security", "find-generic-password", "-s", service, "-w"] + (["-a", account] if account else [])
    reply = subprocess.run(ask, capture_output=True, text=True, timeout=60)
    return reply.stdout.strip() or None if reply.returncode == 0 else None
