"""Zed, with the editor's own login from the macOS keychain. Format from CodexBar (MIT)."""
import re
import subprocess
import sys

from common import HOME

from .common import SignInAgain, Source, amount, report, request, window

SERVER = "https://zed.dev"


def credentials():
    """"<user id> <token>", as Zed sends it. It is an internet password, which keychain() does not read."""
    for kind in ("internet", "generic"):
        find = ["security", f"find-{kind}-password", "-s", SERVER]
        about = subprocess.run(find, capture_output=True, text=True, timeout=60)
        user = re.search(r'"acct"<blob>="([^"]+)"', about.stdout)
        if about.returncode == 0 and user:
            secret = subprocess.run([*find, "-w"], capture_output=True, text=True, timeout=60)
            if secret.returncode == 0:
                return f"{user[1]} {secret.stdout.strip()}"
    raise SignInAgain("Sign in from the Zed editor")


def parse(reply):
    plan = reply["plan"]
    predictions = plan["usage"]["edit_predictions"]
    limit = predictions["limit"]  # "unlimited", {"limited": 2000} or, in older replies, 2000.
    if isinstance(limit, dict):
        limit = limit["limited"]
    ends = (plan.get("subscription_period") or {}).get("ended_at")
    if limit == "unlimited":
        windows = [window("Edit predictions", resets_at=ends, money="Unlimited")]
    else:
        windows = [amount("Edit predictions", predictions["used"], limit, unit="predictions", resets_at=ends)]
    if plan.get("has_overdue_invoices"):
        windows.append(window("Billing", 0, money="Overdue invoices"))
    return report("Zed", windows, reply["user"].get("github_login"), plan["plan_v3"].replace("_", " ").title())


def fetch():
    return [parse(request("https://cloud.zed.dev/client/users/me", {"Authorization": credentials()}))]


SOURCES = [Source("zed", "Zed", "Signed in to the Zed editor (macOS)",
                  lambda: sys.platform == "darwin" and (HOME / ".config/zed").is_dir(), fetch)]
