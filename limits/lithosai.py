"""LithosAI prepaid credits and spend. Format from CodexBar (MIT)."""
import re
from datetime import datetime, timezone

from .common import LimitError, amount, cookie, key_source, optional, report, request

API = "https://console.lithosai.cloud/api/"


def fetch(pasted):
    csrf = re.search(r"__Host-console_csrf=([^;\s]+)", pasted)
    if not csrf or "__Host-console_session=" not in pasted:
        raise LimitError("The pasted cookie needs both __Host-console_session and __Host-console_csrf")
    headers = {**cookie(pasted), "X-Console-Csrf": csrf[1]}
    me = request(API + "me", headers)
    organization = me["activeOrganization"]["id"]
    if not re.fullmatch(r"[\w-]{1,128}", organization, re.A):
        raise LimitError("LithosAI sent an organization ID that is not valid")
    headers["X-Organization-Id"] = organization
    billing = request(API + "billing", headers)
    windows = [amount("Prepaid credits, on hold" if billing.get("onHold") else "Prepaid credits",
                      left=billing["balanceNanos"] / 1e9, unit="$")]
    today = datetime.now(timezone.utc).date().isoformat()
    days = optional(f"{API}billing/spend?start={today[:8]}01&end={today}", headers).get("days")
    if days is not None:
        windows += [amount("Today (UTC)", sum(d["nanos"] for d in days if d["day"] == today) / 1e9, unit="$"),
                    amount("Month", sum(d["nanos"] for d in days) / 1e9, unit="$")]
    return [report("LithosAI", windows, me["user"].get("email"))]


SOURCES = [key_source("lithosai", "LithosAI", "LITHOSAI_COOKIE",
                      "The Cookie header of a signed-in console.lithosai.cloud request", fetch)]
