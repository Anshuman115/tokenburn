"""A relay that runs New API: the account's balance, or the quota of one key. Format from token-monitor (MIT)."""
from common import setting

from .common import LimitError, Source, address, amount, bearer, needs, optional, report, request, window


def ask(url, headers):
    """New API reports a refusal with success or code set to false."""
    reply = request(url, headers)
    if reply.get("success") is False or reply.get("code") is False or not reply.get("data"):
        raise LimitError("The New API server did not give the quota")
    return reply["data"]


def fetch():
    base = address("NEWAPI_BASE_URL").removesuffix("/v1")
    # Amounts are quota units, and this many make one dollar. The status page needs no login.
    unit = (optional(base + "/api/status").get("data") or {}).get("quota_per_unit") or 500_000
    if token := setting("NEWAPI_ACCESS_TOKEN"):
        headers = bearer(token)
        if user := setting("NEWAPI_USER_ID"):
            headers["New-Api-User"] = user
        account = ask(base + "/api/user/self", headers)
        if account.get("unlimited_quota") or account["quota"] == -1:
            balance = window("Balance", money="Unlimited")
        else:  # quota is what is left, not the size of the quota.
            balance = amount("Balance", left=max(0, account["quota"]) / unit, unit="$")
        return [report("New API", [balance, amount("All time", account["used_quota"] / unit, unit="$")],
                       plan=account.get("group"))]
    key = ask(base + "/api/usage/token/", bearer(setting("NEWAPI_API_KEY")))
    if key.get("unlimited_quota"):
        return [report("New API", [window("Key quota", money="Unlimited")])]
    return [report("New API", [amount("Key quota", key["total_used"] / unit, left=max(0, key["total_available"]) / unit,
                                      unit="$")])]


SOURCES = [Source("newapi", "New API relay",
                  needs("NEWAPI_BASE_URL", "The relay's address, and either an API key or an account access token",
                        optional={"NEWAPI_API_KEY": "API key", "NEWAPI_ACCESS_TOKEN": "Access token, for the account balance",
                                  "NEWAPI_USER_ID": "User ID, with the access token"}),
                  lambda: bool(setting("NEWAPI_BASE_URL") and (setting("NEWAPI_API_KEY") or setting("NEWAPI_ACCESS_TOKEN"))),
                  fetch)]
