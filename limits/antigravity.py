"""Antigravity. Format from token-monitor and quotio (MIT)."""
import base64
import json
import sys
from time import time

from common import HOME, app_support, epoch

from .common import LimitError, SignInAgain, Source, bearer, keychain, optional, report, request, window
from .gemini import ASSIST, project_of

DAILY = "https://daily-cloudcode-pa.googleapis.com/v1internal:"
AGENT = "antigravity/hub/2.23.1 darwin/arm64"  # Google lists the limits only for a client with this name.


def found():
    return sys.platform == "darwin" and (app_support("Antigravity").is_dir() or (HOME / ".gemini/antigravity-cli").is_dir())


def login():
    saved = keychain("gemini", "antigravity")
    if not saved:
        raise SignInAgain("Not signed in to Antigravity on this computer")
    if saved.startswith("go-keyring-base64:"):
        saved = base64.b64decode(saved.partition(":")[2])
    token = json.loads(saved)["token"]
    if not token.get("access_token") or (epoch(token.get("expiry")) or float("inf")) <= time():
        raise SignInAgain("The Antigravity login has expired. Open Antigravity to renew it")
    return token["access_token"]


def fetch():
    headers = {**bearer(login()), "User-Agent": AGENT}
    assist = optional(DAILY + "loadCodeAssist", headers, {"metadata": {"ideType": "ANTIGRAVITY"}})
    project = project_of(assist)
    body = {"project": project} if project else {}
    # Antigravity itself uses the daily address. The other one can show an unused limit for the same account.
    try:
        windows = parse(request(DAILY + "retrieveUserQuotaSummary", headers, body))
    except LimitError as error:
        if error.code in (401, 429):
            raise
        windows = []
    windows = windows or parse(request(ASSIST + "retrieveUserQuotaSummary", headers, body))
    if not windows:
        raise LimitError("Antigravity gave no quota for this account")
    account = optional("https://www.googleapis.com/oauth2/v2/userinfo", headers).get("email")
    plan = (assist.get("paidTier") or {}).get("name") or (assist.get("currentTier") or {}).get("name")
    return [report("Antigravity", windows, account, plan, "google-antigravity")]


def parse(quota):
    windows = []
    for group in quota.get("groups") or []:
        for bucket in group.get("buckets") or []:
            if bucket.get("disabled") or bucket.get("remainingFraction") is None:
                continue
            name, duration = {"5h": ("5 hours", 18000), "weekly": ("Week", 604800)}.get(
                bucket.get("window"), (bucket.get("displayName"), None))
            reset = epoch(bucket.get("resetTime")) or None  # An unused window can say 1970.
            windows.append(window(f"{name}, {group.get('displayName')}", bucket["remainingFraction"], reset, duration))
    return windows


SOURCES = [Source("antigravity", "Antigravity", "Signed in with Antigravity on a Mac", found, fetch)]
