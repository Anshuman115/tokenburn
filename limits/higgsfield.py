"""Higgsfield credits, from the login of its command-line tool. Format from CodexBar (MIT)."""
from time import time

from common import HOME, setting

from .common import LimitError, SignInAgain, Source, amount, bearer, read_json, report, request

FOLDER = HOME / ".config/higgsfield"


def fetch():
    login = read_json(FOLDER / "credentials.json")
    if login["token_type"].lower() != "bearer" or login["expires_at"] <= time():
        raise SignInAgain("Run higgsfield auth login to sign in again")
    workspace = setting("HIGGSFIELD_WORKSPACE_ID") or read_json(FOLDER / "config.json").get("workspace_id")
    if not workspace:
        raise LimitError("Select a workspace with higgsfield workspace set")
    data = request("https://fnf-api-gw.higgsfield.ai/fnf/developer/v2alpha/account/balance",
                   {**bearer(login["access_token"]), "hf-workspace-id": workspace.lower()})
    return [report("Higgsfield", [amount("Credits", left=data["credits"], unit="credits")],
                   plan=data.get("subscription_plan_type"))]


SOURCES = [Source("higgsfield", "Higgsfield", "Signed in with the Higgsfield CLI",
                  lambda: (FOLDER / "credentials.json").is_file(), fetch)]
