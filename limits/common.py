"""What every limit check returns.

A module in this folder defines SOURCES, a list of Source(id, name, login, found, fetch):
  id     short and stable, such as "copilot". It is what the settings file stores.
  name   the subscription's own name, shown to people
  login  one sentence that says where the login comes from, such as "Signed in with the Copilot CLI" or, for a key
         the person must give, needs("OPENROUTER_API_KEY", "...where to get it")
  found  returns True if that login is on this machine. It may look for files and settings, but must not open a
         keychain, use the network or run a program.
  fetch  returns a list of reports, one for each account, made with report()
fetch may read the login another tool saved, but must never change it, renew it or log it. Renewing would sign the
other tool out. If the login has expired, raise SignInAgain. Never call anything that spends quota or changes the account.
"""
import json
import subprocess
import sys
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from time import time
from typing import Callable, NamedTuple

from common import epoch, setting


class Source(NamedTuple):
    id: str
    name: str
    login: str | dict
    found: Callable[[], bool]
    fetch: Callable[[], list]


class LimitError(Exception):
    """The message is shown to the person, so say what happened in plain words, with no secrets."""


class SignInAgain(LimitError):
    pass


class RateLimited(LimitError):
    def __init__(self, wait=None):
        super().__init__("The provider asked for a pause")
        self.wait = wait


def needs(setting_name, help):
    """A key the person pastes in, and where to get it."""
    return {"setting": setting_name, "help": help}


def key_source(id, name, setting_name, help, fetch):
    """A source whose login is one key. fetch is called with that key."""
    return Source(id, name, needs(setting_name, help), lambda: bool(setting(setting_name)), lambda: fetch(setting(setting_name)))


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


def report(provider, windows, account="", plan="", logs=None, resets=(), fetched_at=None):
    """One account.

    account  an email or name, not a secret
    logs     the provider name in the usage rows, so today's cost can be shown beside the limit, or None
    resets   when each saved reset expires, or None for one that does not
    """
    expiry = sorted((epoch(r) for r in resets), key=lambda at: at or float("inf"))
    return {"provider": provider, "account": account or "", "plan": plan or "", "logs": logs, "windows": windows,
            "resets": [{"expiresAt": at} for at in expiry], "fetchedAt": epoch(fetched_at) or time()}


def request(url, headers=None, body=None, method=None, timeout=15):
    """Ask a provider over HTTPS and return the reply as parsed JSON. body is sent as JSON, or as it is if it is bytes."""
    if not url.startswith("https://") and not url.startswith(("http://localhost", "http://127.0.0.1")):
        raise LimitError("Logins are only sent over HTTPS")
    data = body if isinstance(body, bytes | None) else json.dumps(body).encode()
    ask = urllib.request.Request(url, data, {"Accept": "application/json", "User-Agent": "tokenburn", **(headers or {})},
                                 method=method)
    if data is not None and not isinstance(body, bytes):
        ask.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(ask, timeout=timeout) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RateLimited(retry_after(error.headers.get("Retry-After"))) from None
        if error.code in (401, 403):
            raise SignInAgain("The login was refused. Sign in again") from None
        raise LimitError(f"The provider answered with error {error.code}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        raise LimitError("The provider could not be reached") from None
    except ValueError:
        raise LimitError("The provider's answer was not in a known form") from None


class SameHost(urllib.request.HTTPRedirectHandler):
    """A redirect to another site must not take the login with it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and (new.host, new.type) != (req.host, req.type):
            raise LimitError("The provider sent the request to another site")
        return new


OPENER = urllib.request.build_opener(SameHost)


def retry_after(value):
    if not value:
        return None
    return float(value) if value.isdigit() else max(0, parsedate_to_datetime(value).timestamp() - time())


def read_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise SignInAgain("Not signed in on this computer") from None


def keychain(service, account=None):
    """A login another tool saved in the macOS keychain. macOS asks the person first, and only fetch may call this."""
    if sys.platform != "darwin":
        return None
    ask = ["security", "find-generic-password", "-s", service, "-w"] + (["-a", account] if account else [])
    reply = subprocess.run(ask, capture_output=True, text=True, timeout=60)
    return reply.stdout.strip() or None if reply.returncode == 0 else None
