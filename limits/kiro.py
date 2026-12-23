"""Kiro, with the CLI's own login. Format from CodexBar (MIT)."""
import json
import sqlite3
import sys
from contextlib import closing

from common import app_support, database, folder, setting

from .common import LimitError, SignInAgain, Source, amount, bearer, report, request

ENDPOINTS = {"us-east-1": "https://codewhisperer.us-east-1.amazonaws.com/",
             "eu-central-1": "https://q.eu-central-1.amazonaws.com/"}


def state_file():
    if setting("KIRO_DATA_DIR"):
        root = folder("KIRO_DATA_DIR", "")
    elif sys.platform == "darwin":
        root = app_support("kiro-cli")
    else:
        root = folder("XDG_DATA_HOME", "~/.local/share") / "kiro-cli"
    return root / "data.sqlite3"


def login():
    """(access token, profile ARN or None). The CLI renews the token."""
    if not state_file().is_file():
        raise SignInAgain("Run `kiro-cli login`")
    try:
        with closing(database(state_file())) as db:
            logins = {row["key"]: json.loads(row["value"]) for row in db.execute(
                "SELECT key, value FROM auth_kv WHERE key IN ('kirocli:odic:token', 'kirocli:social:token')")}
            profile = db.execute("SELECT value FROM state WHERE key = 'api.codewhisperer.profile'").fetchone()
    except sqlite3.Error:
        raise LimitError("Kiro's saved login could not be read") from None
    token = (logins.get("kirocli:odic:token") or logins.get("kirocli:social:token") or {}).get("access_token")
    if not token:
        raise SignInAgain("Run `kiro-cli login`")
    return token, json.loads(profile["value"])["arn"] if profile else None


def endpoint(arn):
    """A Builder ID login can have no profile. The token is not sent to a region with no known endpoint."""
    region = arn.split(":")[3] if arn else "us-east-1"
    if region not in ENDPOINTS:
        raise LimitError(f"Kiro's profile is in {region}, which this check does not know")
    return ENDPOINTS[region]


def parse(reply):
    credit = next((x for x in reply["usageBreakdownList"] if x["resourceType"] == "CREDIT"), None)
    if not credit:
        raise LimitError("Kiro did not report any credits")
    resets = credit.get("nextDateReset") or reply.get("nextDateReset")
    overage = credit.get("currentOveragesWithPrecision") or 0
    windows = []

    def add(name, used, limit, resets_at):
        windows.append(amount(name, used, limit, unit="credits", resets_at=resets_at))

    bonuses = credit.get("bonuses") or []
    if not bonuses:  # With a bonus, the plan's usage includes what the bonus paid for, and the two cannot be told apart.
        add("Month", credit["currentUsageWithPrecision"] - overage, credit["usageLimitWithPrecision"], resets)
    for bonus in bonuses:
        used = bonus.get("currentUsageWithPrecision", bonus.get("currentUsage"))
        limit = bonus.get("usageLimitWithPrecision", bonus.get("usageLimit"))
        if used is not None and limit:
            add(bonus.get("displayName") or "Bonus", used, limit, bonus.get("expiresAt"))
    status = (reply.get("overageConfiguration") or {}).get("overageStatus")
    if status == "ENABLED" and (cap := credit.get("overageCapWithPrecision")):
        add("Overage", overage, cap, resets)
    return report("Kiro", windows)


def fetch():
    token, arn = login()
    headers = {**bearer(token), "Content-Type": "application/x-amz-json-1.0",
               "X-Amz-Target": "AmazonCodeWhispererService.GetUsageLimits"}
    # As bytes, because AWS wants its own content type.
    return [parse(request(endpoint(arn), headers, json.dumps({"profileArn": arn} if arn else {}).encode()))]


SOURCES = [Source("kiro", "Kiro", "Signed in with `kiro-cli login`", lambda: state_file().is_file(), fetch)]
