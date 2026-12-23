"""GitKraken AI. Format from CodexBar (MIT)."""
from common import setting

from .common import bearer, key_source, report, request, window


def parse(reply):
    data = reply["data"]
    windows = []
    for name, quota in (("Week", data), ("Shared pool", data.get("organization"))):
        if not quota:
            continue
        used, limit = quota["used"], quota["limit"]
        if limit > 0:
            text = f"{used:,.0f} of {limit:,.0f} credits"
        else:
            text = f"{used:,.0f} credits used, {'unlimited' if limit == -1 else 'no allowance'}"
        windows.append(window(name, 1 - used / limit if limit > 0 else None, data["resetsOn"], 7 * 86400, text))
    return report("GitKraken AI", windows)


def fetch(token):
    headers = {**bearer(token), "Client-Name": "tokenburn", "Client-Version": "1.0"}
    if organization := setting("GITKRAKEN_ORG_ID"):
        headers["gk-org-id"] = organization
    return [parse(request("https://api.gitkraken.dev/v1/ai-tasks/usage", headers))]


SOURCES = [key_source("gitkraken", "GitKraken AI", "GITKRAKEN_API_TOKEN", "A GitKraken access token", fetch,
                      optional={"GITKRAKEN_ORG_ID": "Organization ID"})]
