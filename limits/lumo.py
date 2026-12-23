"""Proton Lumo API credits. Format from CodexBar (MIT), which took it from LLimit (Unlicense)."""
import re

from common import HOME, folder, setting

from .common import LimitError, Source, amount, bearer, needs, read_json, report, request


def home():
    return folder("LUMO_HOME", HOME / ".lumo")


def login():
    """Headers from the pasted cookie, else from the file login of the Lumo Code command."""
    if pasted := setting("LUMO_COOKIE"):
        found = re.fullmatch(r"(?:cookie:)?\s*AUTH-([\w-]+)=([\w.+/~-][\w.+/=~-]*)", pasted.strip(), re.I | re.A)
        if not found:
            raise LimitError("The Lumo cookie must be a single AUTH-<UID>=<value>")
        return {"x-pm-uid": found[1], "x-pm-appversion": "web-lumo@2.1.2.4", "Cookie": f"AUTH-{found[1]}={found[2]}"}
    account = read_json(home() / "account.json")
    if (account.get("store") != "file" or account.get("api_url") != "https://lumo.proton.me/api"
            or account.get("client_id") not in ("linux-lumo-cli", "macos-lumo-cli")):
        raise LimitError("This Lumo Code login cannot be read here. Paste the AUTH cookie instead")
    tokens = read_json(home() / "credentials.json")["tokens"]
    return {"x-pm-uid": tokens["uid"], "x-pm-appversion": f"{account['client_id']}@0.6.8", **bearer(tokens["access_token"])}


def fetch():
    reply = request("https://lumo.proton.me/api/payments/v5/products/lumo-credit",
                    {"Accept": "application/vnd.protonmail.v1+json", **login()})
    if reply.get("Code") != 1000:
        raise LimitError("Lumo could not report the credit balance")
    return [report("Proton Lumo", [amount("API balance", left=max(0, float(reply["Balance"])), unit="credits")])]


SOURCES = [Source("lumo", "Proton Lumo",
                  needs("LUMO_COOKIE", "Signed in with Lumo Code, or paste the AUTH-<UID>=<value> cookie from lumo.proton.me"),
                  lambda: bool(setting("LUMO_COOKIE")) or (home() / "credentials.json").is_file(), fetch)]
