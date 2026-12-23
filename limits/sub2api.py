"""Quota, rate limits and balance of a Sub2API key. Format from CodexBar and quotio (MIT)."""
from .common import LimitError, SignInAgain, address, amount, bearer, key_source, report, request, usd, window

RATES = {"5h": ("5 hours", 18000), "1d": ("Day", 86400), "7d": ("Week", 604800)}


def parse(reply):
    if reply.get("isValid") is False:
        raise SignInAgain("Sub2API says this key is not valid")

    def unit_of(row):
        unit = row.get("unit") or reply.get("unit") or "USD"
        return "$" if unit == "USD" else unit

    windows = []
    plan, quota = reply.get("subscription"), reply.get("quota")
    if plan is not None:  # A subscription's own limits stand in for the key quota.
        for span, name, duration in (("daily", "Day", 86400), ("weekly", "Week", 604800), ("monthly", "Month", None)):
            used, limit = plan.get(f"{span}_usage_usd"), plan.get(f"{span}_limit_usd")
            if limit and used is not None:
                windows.append(amount(name, used, limit, unit="$", duration=duration))
    elif quota and quota["limit"] > 0:
        windows.append(amount("Key quota", quota["used"], quota["limit"], unit=unit_of(quota)))
    for rate in reply.get("rate_limits") or []:
        name, duration = RATES.get(rate["window"].lower(), (rate["window"], None))
        windows.append(amount(f"Rate limit, {name}", rate["used"], rate["limit"], unit="$", resets_at=rate.get("reset_at"),
                              duration=duration))
    if reply.get("balance") is not None:
        windows.append(amount("Balance", left=reply["balance"], unit=unit_of(reply)))
    today = ((reply.get("usage") or {}).get("today") or {}).get("actual_cost")
    if today is not None:
        windows.append(window("Today", money=f"{usd(today)} spent"))
    if not windows:
        raise LimitError("Sub2API sent no limits for this key")
    return report("Sub2API", windows, plan=reply.get("planName"))


def fetch(key):
    url = address("SUB2API_URL").removesuffix("/usage").removesuffix("/v1")
    return [parse(request(f"{url}/v1/usage?days=30&timezone=UTC", bearer(key)))]


SOURCES = [key_source("sub2api", "Sub2API", "SUB2API_API_KEY", "A key for your Sub2API gateway", fetch,
                      also={"SUB2API_URL": "Address"})]
