"""Devin CLI and Devin Desktop. Format from tokscale, openusage and quotio (MIT)."""
import json
import os
import tomllib

from common import app_support, folder, setting

from .common import LimitError, SignInAgain, Source, amount, number, report, request, window
from .vscode import state_file, state_value

SERVER = "https://server.codeium.com"


def credentials_file():
    if os.name == "nt" and not setting("XDG_DATA_HOME"):
        return app_support("devin") / "credentials.toml"
    return folder("XDG_DATA_HOME", "~/.local/share") / "devin/credentials.toml"


def check_server(saved):
    """A key made for another server must not be sent to Codeium."""
    server = saved.get("api_server_url") or saved.get("apiServerUrl")
    if server and server.rstrip("/") != SERVER:
        raise LimitError("This Devin login belongs to another server")


def given_key():
    return setting("DEVIN_API_KEY") or setting("DEVIN_WINDSURF_API_KEY")


def cli_key():
    if key := given_key():
        return key
    path = credentials_file()
    saved = tomllib.loads(path.read_text()) if path.is_file() else {}
    check_server(saved)
    if not saved.get("windsurf_api_key"):
        raise SignInAgain("Run `devin auth login`")
    return saved["windsurf_api_key"]


def desktop_key():
    saved = json.loads(state_value("Devin", "windsurfAuthStatus") or "{}")
    check_server(saved)
    if not saved.get("apiKey"):
        raise SignInAgain("Sign in to Devin Desktop")
    return saved["apiKey"]


def quota(name, left, resets_at, duration):
    if left == -1:
        return window(name, money="Unlimited")
    return window(name, left / 100, resets_at, duration)


def parse(reply):
    user = reply["userStatus"]
    plan = user.get("planStatus") or {}
    info = plan.get("planInfo") or {}

    def left(kind):
        percent = number(plan.get(f"{kind}QuotaRemainingPercent"))
        # The reply leaves out zeros, so a reset time without a percentage means it is used up.
        return 0 if percent is None and plan.get(f"{kind}QuotaResetAtUnix") else percent

    daily, weekly = left("daily"), left("weekly")
    if info.get("hideDailyQuota"):  # A plan with only a weekly limit can report it in the daily field.
        daily, weekly = None, daily if weekly is None else weekly
    windows = []
    if daily is not None:
        windows.append(quota("Day", daily, plan.get("dailyQuotaResetAtUnix"), 86400))
    if weekly is not None:
        windows.append(quota("Week", weekly, plan.get("weeklyQuotaResetAtUnix"), 7 * 86400))
    if (micros := number(plan.get("overageBalanceMicros"))) is not None:
        windows.append(amount("Extra usage balance", left=micros / 1e6, unit="$"))
    if not windows:
        raise LimitError("Devin did not report any quota")
    return report("Devin", windows, user.get("email"), info.get("planName"))


def fetch(key):
    body = {"metadata": {"apiKey": key, "ideName": "devin", "ideVersion": "1.108.2", "extensionName": "devin",
                         "extensionVersion": "1.108.2", "locale": "en"}}
    return [parse(request(f"{SERVER}/exa.seat_management_pb.SeatManagementService/GetUserStatus",
                          {"Connect-Protocol-Version": "1"}, body))]


SOURCES = [
    Source("devin", "Devin", "Signed in with the Devin CLI, or DEVIN_API_KEY",
           lambda: bool(given_key()) or credentials_file().is_file(), lambda: fetch(cli_key())),
    Source("devin-desktop", "Devin Desktop", "Signed in to Devin Desktop",
           lambda: state_file("Devin").is_file(), lambda: fetch(desktop_key())),
]
