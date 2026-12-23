"""ClinePass. Format from codeburn and CodexBar (MIT)."""
from time import time

from common import epoch, folder, setting

from .common import LimitError, SignInAgain, Source, bearer, read_json, report, request, window

SPANS = {"five_hour": ("5 hours", 5 * 3600), "weekly": ("Week", 7 * 86400), "monthly": ("Month", 30 * 86400)}


def providers_file():
    data = folder("CLINE_DATA_DIR", folder("CLINE_DIR", "~/.cline") / "data")
    return folder("CLINE_PROVIDER_SETTINGS_PATH", data / "settings/providers.json")


def given_key():
    return setting("CLINEPASS_API_KEY") or setting("CLINE_API_KEY")


def saved_login():
    """As in Cline, its own sign-in wins over a key that is still in the file."""
    settings = ((read_json(providers_file()).get("providers") or {}).get("cline") or {}).get("settings") or {}
    auth = settings.get("auth") or {}
    if token := auth.get("accessToken"):
        if (expires := epoch(auth.get("expiresAt"))) and expires <= time():
            raise SignInAgain("The Cline login has expired. Send a message in Cline or run `cline auth`")
        return token if token.startswith("workos:") else f"workos:{token}"
    if key := settings.get("apiKey") or auth.get("apiKey"):
        return key
    raise SignInAgain("Run `cline auth`")


def parse(reply):
    limits = reply["data"]["limits"] if reply.get("success") else []
    windows = [window(SPANS[limit["type"]][0], 1 - limit["percentUsed"] / 100, limit.get("resetsAt"), SPANS[limit["type"]][1])
               for limit in limits if limit["type"] in SPANS]
    if not windows:
        raise LimitError("ClinePass did not report any limits")
    return report("ClinePass", windows)


def fetch():
    key = given_key() or saved_login()
    return [parse(request("https://api.cline.bot/api/v1/users/me/plan/usage-limits", bearer(key)))]


SOURCES = [Source("clinepass", "ClinePass", "Signed in with Cline, or CLINEPASS_API_KEY",
                  lambda: bool(given_key()) or providers_file().is_file(), fetch)]
