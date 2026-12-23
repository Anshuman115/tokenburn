"""v0. Format from CodexBar (MIT)."""
from urllib.parse import quote

from common import setting

from .common import amount, bearer, key_source, report, request, window

API = "https://api.v0.dev/v1"


def parse(billing, rates):
    """v0 does not say what its credits are worth, so they are not shown as dollars."""
    data = billing["data"]
    if billing["billingType"] == "token":
        limit, left, resets = data["balance"]["total"], data["balance"]["remaining"], data["billingCycle"].get("end")
    else:
        limit, left, resets = data["limit"], data.get("remaining"), data.get("reset")
    windows = []
    if left is not None:
        windows.append(amount("Credits", limit=limit, left=left, unit="credits", resets_at=resets))
    if on_demand := data.get("onDemand"):
        windows.append(amount("On-demand credits", left=on_demand["balance"], unit="credits"))
    if rates.get("remaining") is not None and rates["limit"]:
        windows.append(window("Rate limit", rates["remaining"] / rates["limit"], rates.get("reset")))
    return report("v0", windows)


def fetch(key):
    scope = setting("V0_SCOPE")
    query = f"?scope={quote(scope, safe='')}" if scope else ""
    return [parse(request(f"{API}/user/billing{query}", bearer(key)), request(f"{API}/rate-limits{query}", bearer(key)))]


SOURCES = [key_source("v0", "v0", "V0_API_KEY", "An API key from v0.app/settings/keys", fetch,
                      optional={"V0_SCOPE": "Project or team"})]
