"""GitHub Copilot. Format from codeburn, CodexBar, openusage and quotio (MIT)."""
import base64
import os
import re
from pathlib import Path

from common import HOME, folder

from .common import LimitError, Source, amount, each, keychain, number, optional, read_json, report, request, window

HEADERS = {"Editor-Version": "vscode/1.96.2", "Editor-Plugin-Version": "copilot-chat/0.26.7",
           "User-Agent": "GitHubCopilotChat/0.26.7", "X-Github-Api-Version": "2025-04-01"}


def plugin_files():
    roots = [HOME / ".config/github-copilot"]
    if os.name == "nt":
        roots.insert(0, Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData/Local") / "github-copilot")
    return [path for root in roots for name in ("hosts.json", "apps.json") if (path := root / name).is_file()]


def gh_file():
    return folder("GH_CONFIG_DIR", "~/.config/gh") / "hosts.yml"


def found():
    return bool(plugin_files()) or gh_file().is_file()


def gh_hosts(text):
    """{host: {"user": ..., "oauth_token": ...}} from gh's hosts.yml: the active account of each host."""
    hosts, host, indent = {}, None, 0
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if not depth:
            host, indent = hosts.setdefault(line.strip().rstrip(":"), {}), 0
            continue
        indent = indent or depth
        key, _, value = line.strip().partition(":")
        # Deeper lines are under "users:", which also holds the accounts that are not active.
        if depth == indent and key in ("user", "oauth_token") and value.strip():
            host[key] = value.strip().strip("'\"")
    return hosts


def known(host):
    """A login is sent only to GitHub's own hosts."""
    return bool(re.fullmatch(r"github\.com|[a-z0-9-]+\.ghe\.com", host))


def logins():
    """{(host, token)} from the editor plugins and the GitHub CLI."""
    out = {}
    for path in plugin_files():
        for key, value in read_json(path).items():
            # A key is a host, "host:app id", or on old plugins a bare app name, which means github.com.
            host = key.split("://")[-1].split(":")[0]
            if token := value.get("oauth_token"):
                out[host if "." in host else "github.com", token] = None
    if gh_file().is_file():
        for host, entry in gh_hosts(gh_file().read_text()).items():
            token = entry.get("oauth_token")
            if not token and entry.get("user") and known(host):
                token = keychain(f"gh:{host}", entry["user"])
                if token and token.startswith("go-keyring-base64:"):
                    token = base64.b64decode(token.partition(":")[2]).decode()
            if token:
                out[host, token] = None
    return [login for login in out if known(login[0])]


def check(login):
    host, token = login
    api = f"https://api.{host}"
    headers = {**HEADERS, "Authorization": f"token {token}"}
    usage = request(f"{api}/copilot_internal/user", headers)
    return [parse(usage, optional(f"{api}/user", headers).get("login"))]


def parse(data, account=""):
    if data.get("access_type_sku") == "subscription_ended":
        raise LimitError("The Copilot subscription has ended")
    resets = data.get("quota_reset_date") or data.get("limited_user_reset_date")
    if isinstance(resets, str) and len(resets) == 10:  # A date alone means midnight UTC.
        resets += "T00:00:00+00:00"
    snapshots = data.get("quota_snapshots") or {}
    windows = []
    for key, name in (("premium_interactions", "Premium requests"), ("chat", "Chat"), ("completions", "Completions")):
        one = snapshots.get(key) or {}
        total, remaining, percent, over, used = (
            number(one.get(field)) for field in ("entitlement", "remaining", "percent_remaining", "overage_count", "credits_used"))
        if one.get("unlimited") or total in (0, -1) or remaining == -1:  # 0 is a quota the plan does not have.
            continue
        # Token billing can report a full, unused quota together with an overage. That quota says nothing.
        if data.get("token_based_billing") and over and used == 0 and percent == 100:
            continue
        if percent is None and total and remaining is not None:
            percent = remaining / total * 100
        if percent is not None:
            windows.append(window(name, percent / 100, resets))
    if not windows:  # The free plan.
        remaining, total = data.get("limited_user_quotas") or {}, data.get("monthly_quotas") or {}
        windows = [window(name, remaining[key] / total[key], resets)
                   for key, name in (("chat", "Chat"), ("completions", "Completions"))
                   if total.get(key) and remaining.get(key) is not None]
    used = number((snapshots.get("premium_interactions") or {}).get("credits_used"))
    if not windows and data.get("token_based_billing") and used:
        windows = [amount("Credits", used, unit="credits", resets_at=resets)]
    if not windows and not data.get("token_based_billing") and not any(s.get("unlimited") for s in snapshots.values()):
        raise LimitError("Copilot gave no quota for this account")
    plan = (data.get("copilot_plan") or "").replace("_", " ").title()
    return report("Copilot", windows, account, plan, "github-copilot")


SOURCES = [Source("copilot", "GitHub Copilot", "Signed in with a Copilot editor plugin or the GitHub CLI", found,
                  lambda: each(logins(), check))]
