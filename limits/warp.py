"""Warp. Format from CodexBar (MIT)."""
from common import epoch

from .common import LimitError, amount, bearer, key_source, report, request, window

GRANT = "{ requestCreditsGranted requestCreditsRemaining expiration }"
QUERY = """query GetRequestLimitInfo($requestContext: RequestContext!) {
  user(requestContext: $requestContext) {
    ... on UserOutput {
      user {
        requestLimitInfo { isUnlimited nextRefreshTime requestLimit requestsUsedSinceLastRefresh }
        bonusGrants GRANT
        workspaces { bonusGrantsInfo { grants GRANT } }
      }
    }
  }
}""".replace("GRANT", GRANT)


def parse(reply):
    if reply.get("errors"):
        raise LimitError("Warp could not report usage")
    user = reply["data"]["user"]["user"]
    info = user["requestLimitInfo"]
    if info["isUnlimited"]:
        windows = [window("Month", money="Unlimited")]
    else:
        windows = [amount("Month", info["requestsUsedSinceLastRefresh"], info["requestLimit"], unit="credits",
                          resets_at=info.get("nextRefreshTime"))]
    grants = list(user.get("bonusGrants") or [])
    for workspace in user.get("workspaces") or []:
        grants += (workspace.get("bonusGrantsInfo") or {}).get("grants") or []
    if granted := sum(grant["requestCreditsGranted"] for grant in grants):
        expiries = [epoch(g["expiration"]) for g in grants if g["requestCreditsRemaining"] and g.get("expiration")]
        windows.append(amount("Bonus credits", limit=granted, left=sum(g["requestCreditsRemaining"] for g in grants),
                              unit="credits", resets_at=min(expiries, default=None)))
    return report("Warp", windows)


def fetch(key):
    system = {"category": "macOS", "name": "macOS", "version": "15.0"}
    headers = {**bearer(key), "x-warp-client-id": "warp-app", "x-warp-os-category": "macOS", "x-warp-os-name": "macOS",
               "x-warp-os-version": "15.0", "User-Agent": "Warp/1.0"}  # Warp answers 429 to any other user agent.
    body = {"query": QUERY, "operationName": "GetRequestLimitInfo",
            "variables": {"requestContext": {"clientContext": {}, "osContext": system}}}
    return [parse(request("https://app.warp.dev/graphql/v2?op=GetRequestLimitInfo", headers, body))]


SOURCES = [key_source("warp", "Warp", "WARP_API_KEY", "An API key from Warp's settings", fetch)]
