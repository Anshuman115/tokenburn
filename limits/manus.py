"""Manus credits. Format from CodexBar and token-monitor (MIT)."""
import re

from .common import BROWSER, LimitError, SignInAgain, amount, bearer, key_source, number, report, request

AMOUNTS = ("totalCredits", "freeCredits", "periodicCredits", "addonCredits", "refreshCredits", "maxRefreshCredits",
           "proMonthlyCredits", "eventCredits")


def fetch(pasted):
    found = re.search(r"\bsession_id\s*=\s*([^;\s]+)", pasted)
    token = found[1] if found else pasted.strip()
    if not re.fullmatch(r"[\w.-]+", token):
        raise SignInAgain("The pasted cookie has no session_id")
    headers = {**bearer(token), "Origin": "https://manus.im", "Referer": "https://manus.im/",
               "Connect-Protocol-Version": "1", "User-Agent": BROWSER}
    return [read(request("https://api.manus.im/user.v1.UserService/GetAvailableCredits", headers, {}))]


def read(reply):
    data = next((reply[k] for k in ("data", "result", "response", "availableCredits") if reply.get(k) is not None), reply)
    # Zero amounts are left out of the reply, so a reply with none of them is a changed format, not an empty account.
    if not any(key in data for key in AMOUNTS):
        raise LimitError("Manus sent no credit amounts")
    total, left, monthly, refresh, most = (number(data.get(key)) or 0 for key in (
        "totalCredits", "periodicCredits", "proMonthlyCredits", "refreshCredits", "maxRefreshCredits"))
    windows = [amount("Balance", left=total, unit="credits")]
    if monthly > 0:
        windows.append(amount("Month", left=min(left, monthly), limit=monthly, unit="credits"))
    if most > 0:
        reset, name = data.get("nextRefreshTime"), (data.get("refreshInterval") or "Refresh").capitalize()
        if isinstance(reset, int | float):
            reset += 978307200  # Numeric dates count from 2001.
        windows.append(amount(name, left=min(refresh, most), limit=most, unit="credits", resets_at=reset,
                              duration=86400 if name == "Daily" else None))
    return report("Manus", windows)


SOURCES = [key_source("manus", "Manus", "MANUS_COOKIE", "The session_id cookie from a signed-in manus.im", fetch)]
