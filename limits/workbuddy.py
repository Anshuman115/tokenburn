"""WorkBuddy credits. Format from token-monitor (MIT)."""
import os
from datetime import datetime, timedelta
from pathlib import Path
from time import time

from common import HOME, app_support, epoch, setting

from .common import (
    LimitError,
    RateLimited,
    SignInAgain,
    Source,
    amount,
    bearer,
    each,
    key_source,
    number,
    read_json,
    read_reply,
    report,
    request,
)

CHINA, INTERNATIONAL = "https://copilot.tencent.com", "https://www.workbuddy.ai"
FILES = {"workbuddy-desktop.info": CHINA, "workbuddy-desktop-ai.info": INTERNATIONAL}


def saved():
    """(host, file) for each login the app has saved. Signing out leaves the file and adds a marker beside it."""
    folders = [app_support("CodeBuddyExtension")]
    if os.name == "nt":
        folders.insert(0, Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData/Local") / "CodeBuddyExtension")
    files = [(host, folder / "Data/Public/auth" / name) for folder in folders for name, host in FILES.items()]
    return [(host, path) for host, path in files if path.is_file() and not Path(f"{path}.logged-out").exists()]


def data_of(reply):
    """WorkBuddy answers with HTTP 200 and puts its errors in the body."""
    body = read_reply(reply)
    code = body.get("code", 0)
    if code in (401, 403):
        raise SignInAgain("WorkBuddy refused the login. Sign in again")
    if code == 429:
        raise RateLimited
    if code not in (0, 200):
        raise LimitError(f"WorkBuddy answered with code {code}")
    data = body["data"]
    return data.get("data") or data


def personal(data, account=""):
    data = (data.get("Response") or {}).get("Data") or data
    packs = [pack for pack in data["Accounts"] if pack.get("Status", 0) == 0]  # 3 is a package that is used up.
    if not packs:
        raise LimitError("This WorkBuddy account has no credits")
    limit, left = (sum(number(pack[f"CycleCapacity{size}Precise"]) for pack in packs) for size in ("Size", "Remain"))
    return report("WorkBuddy", [amount("Credits", limit=limit, left=left, unit="credits")], account, "Personal")


def enterprise(data, account=""):
    limit = data["limitNum"] if data["limitNum"] >= 0 else None  # -1 is no limit.
    credits = amount("Credits", data["credit"], limit, unit="credits", resets_at=data.get("cycleResetTime"))
    return report("WorkBuddy", [credits], account, "Enterprise")


def ask(host, token, user=None, organization=None, domain=None, account=""):
    headers = {**bearer(token), "X-User-Id": user, "X-Domain": domain, "X-Enterprise-Id": organization,
               "X-Tenant-Id": organization}
    headers = {name: value for name, value in headers.items() if value}
    if organization:
        path, body, parse = "get-enterprise-user-usage", {}, enterprise
    else:
        now = datetime.now()
        path, parse = "get-user-resource", personal
        body = {"PageNumber": 1, "PageSize": 100, "ProductCode": "p_tcaca", "Status": [0, 3],
                "PackageEndTimeRangeBegin": f"{now:%Y-%m-%d %H:%M:%S}",
                "PackageEndTimeRangeEnd": f"{now + timedelta(days=36865):%Y-%m-%d %H:%M:%S}"}
    if host == INTERNATIONAL:  # Newer. The older address below may still be the one that works.
        try:
            return [parse(request(f"{host}/billing/meter/{path}", headers, body, read=data_of), account)]
        except LimitError as error:
            if error.code != 404:
                raise
    return [parse(request(f"{host}/v2/billing/meter/{path}", headers, body, read=data_of), account)]


def from_file(found):
    host, path = found
    login = read_json(path)
    auth, person = login["auth"], login.get("account") or {}
    token = auth.get("accessToken")
    if isinstance(token, dict):
        raise LimitError("WorkBuddy encrypted this login. Paste its access token under WorkBuddy (token) instead")
    if not token or (auth.get("expiresAt") and epoch(auth["expiresAt"]) <= time()):
        raise SignInAgain("Open WorkBuddy to renew its login")
    return ask(host, token, person.get("uid"), person.get("enterpriseId"), auth.get("domain"),
               person.get("name") or person.get("nickname") or person.get("uid"))


def from_token(token):
    host = INTERNATIONAL if setting("WORKBUDDY_REGION") == "international" else CHINA
    return ask(host, token, setting("WORKBUDDY_USER_ID"), setting("WORKBUDDY_ENTERPRISE_ID"))


SOURCES = [Source("workbuddy", "WorkBuddy", "Signed in with the WorkBuddy app", lambda: bool(saved()),
                  lambda: each(saved(), from_file)),
           key_source("workbuddy-token", "WorkBuddy (token)", "WORKBUDDY_ACCESS_TOKEN",
                      "The access token of a signed-in WorkBuddy request", from_token,
                      optional={"WORKBUDDY_USER_ID": "User ID", "WORKBUDDY_ENTERPRISE_ID": "Enterprise ID, for a company plan",
                                "WORKBUDDY_REGION": ("Region", {"": "China", "international": "International (workbuddy.ai)"})})]
