"""OpenCode Go limits and OpenCode Zen spend. Format from CodexBar and token-monitor (MIT)."""
import json
from contextlib import closing
from time import time

from common import HOME, columns, database, folder, setting

from .common import (
    LimitError,
    SignInAgain,
    Source,
    bearer,
    cookie,
    each,
    key_source,
    needs,
    read_json,
    report,
    request,
    usd,
    window,
)

SITE = "https://opencode.ai"
CONSOLE = f"{SITE}/console/api"


def data_folder():
    return folder("XDG_DATA_HOME", HOME / ".local/share") / "opencode"


def database_file():
    return data_folder() / setting("OPENCODE_DB", "opencode.db")


def saved_login():
    """Headers of the login the OpenCode CLI saved: in its database, or in auth.json from before the database held logins."""
    path = database_file()
    if path.is_file():
        with closing(database(path)) as db:
            if columns(db, "credential"):
                return active_login(db.execute(
                    "SELECT integration_id, value FROM credential WHERE active = 1 AND integration_id IN "
                    "('opencode-go', 'opencode') ORDER BY integration_id != 'opencode-go' LIMIT 2").fetchall())
    entry = read_json(data_folder() / "auth.json").get("opencode-go") or {}
    if entry.get("type") != "api":
        raise SignInAgain("Sign in to OpenCode Go with `opencode auth login`")
    return bearer(entry["key"])


def active_login(rows):
    if not rows:
        raise SignInAgain("Sign in to OpenCode Go with `opencode auth login`")
    if len(rows) == 2 and rows[0]["integration_id"] == rows[1]["integration_id"]:
        raise LimitError("OpenCode has two active logins. Set OPENCODE_API_KEY to the one to check")
    login = json.loads(rows[0]["value"])
    if login["type"] == "key":
        return bearer(login["key"])
    if login["type"] != "oauth" or login["expires"] / 1000 <= time():
        raise SignInAgain("Open OpenCode to renew its login")
    about = login.get("metadata") or {}
    if about.get("server", SITE).rstrip("/") != SITE:
        raise LimitError("This OpenCode login is for another server")  # Its token must not go to opencode.ai.
    return {**bearer(login["access"]), **({"x-opencode-org-id": about["orgID"]} if about.get("orgID") else {})}


def go(reply):
    windows = [window(name, 1 - item["percent"] / 100, item.get("resetsAt"), duration)
               for key, name, duration in (("rolling", "5 hours", 18000), ("weekly", "Week", 604800),
                                           ("monthly", "Month", None))
               if (item := reply["usage"].get(key))]
    if not windows:
        raise LimitError("OpenCode returned no Go limits")
    return report("OpenCode Go", windows, logs="opencode-go")


def fetch_go():
    key = setting("OPENCODE_API_KEY")
    return [go(request(f"{SITE}/zen/go/v1/usage", bearer(key) if key else saved_login()))]


def zen(billing, summary, account=""):
    windows = []
    # Only prepaid pay-as-you-go workspaces have a balance. Money is in units of 1e-8 dollars.
    if billing.get("billingMode") == "prepaid" and billing.get("mode") == "pay-as-you-go":
        windows.append(window("Balance", money=f"{usd(int(billing['balanceMicroCents']) / 1e8)} left"))
    windows.append(window("Last 30 days", money=f"{usd(int(summary['totalCostMicroCents']) / 1e8)} spent"))
    return report("OpenCode Zen", windows, account, logs="opencode")


def fetch_zen(value):
    def check(workspace):
        headers = {**cookie(value), "x-org-id": workspace["id"]}
        return [zen(request(f"{CONSOLE}/billing/status", headers), request(f"{CONSOLE}/usage/summary?range=30d", headers),
                    workspace["id"])]

    workspaces = request(f"{CONSOLE}/orgs", cookie(value))
    if not workspaces:
        raise LimitError("This OpenCode login has no workspace")
    return each(workspaces, check)


SOURCES = [
    Source("opencode-go", "OpenCode Go",
           needs("OPENCODE_API_KEY", "Signed in with `opencode auth login`, or an API key from opencode.ai"),
           lambda: bool(setting("OPENCODE_API_KEY")) or database_file().is_file() or (data_folder() / "auth.json").is_file(),
           fetch_go),
    key_source("opencode-zen", "OpenCode Zen", "OPENCODE_COOKIE",
               "The Cookie header of a request on opencode.ai/console", fetch_zen),
]
