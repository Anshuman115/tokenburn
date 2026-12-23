"""Grok Bot's weekly allowance, read with the Cursor app's login. Format from codeburn (MIT)."""
import sys
from pathlib import Path

from common import HOME

from .common import LimitError, Source, bearer, report, request, window
from .cursor import app_token

URL = "https://api2.cursor.sh/aiserver.v1.DashboardService/GetSandUsageStatus"


def found():
    apps = [Path("/Applications/Grok Bot.app"), HOME / "Applications/Grok Bot.app"] if sys.platform == "darwin" else []
    return any(path.exists() for path in [*apps, HOME / ".grokbot"])


def parse(reply):
    if reply.get("usesPooledEnterpriseAllowance"):
        raise LimitError("Grok Bot uses its enterprise's shared allowance, which has no reading for one account")
    if reply.get("hasNonZeroIncludedLimit") is False:
        raise LimitError("This account has no included Grok Bot allowance")
    week = window("Week", 1 - reply["usagePercent"] / 100, reply.get("nextResetTimestampUtc"), 7 * 86400)
    return report("Grok Bot", [week], plan=reply.get("grokPlanLabel"))


def fetch():
    return [parse(request(URL, {**bearer(app_token()), "Connect-Protocol-Version": "1"}, {}))]


SOURCES = [Source("grokbot", "Grok Bot", "Signed in with the Cursor app, using the account Grok Bot uses", found, fetch)]
