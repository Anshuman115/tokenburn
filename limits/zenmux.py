"""ZenMux subscription and balance. Format from quotio (MIT)."""
from .common import LimitError, amount, bearer, key_source, optional, report, request, usd, window

API = "https://zenmux.ai/api/v1/management"


def parse(subscription, payg):
    if subscription.get("success") is not True:
        raise LimitError("ZenMux did not send the subscription")
    data = subscription["data"]
    windows = [amount(name, quota["used_flows"], quota["max_flows"], unit="flows", resets_at=quota.get("resets_at"),
                      duration=duration)
               for key, name, duration in (("quota_5_hour", "5 hours", 18000), ("quota_7_day", "Week", 604800))
               if (quota := data[key])]
    if payg.get("success") is True and payg["data"]["currency"].lower() == "usd":
        windows.append(window("Balance", money=f"{usd(payg['data']['total_credits'])} left"))
    plan, status = data["plan"]["tier"].capitalize(), data.get("account_status") or "healthy"
    return report("ZenMux", windows, plan=plan if status == "healthy" else f"{plan}, {status}", logs="zenmux")


def fetch(key):
    return [parse(request(f"{API}/subscription/detail", bearer(key)), optional(f"{API}/payg/balance", bearer(key)))]


SOURCES = [key_source("zenmux", "ZenMux", "ZENMUX_MANAGEMENT_API_KEY",
                      "A management API key from zenmux.ai. Ordinary API keys do not work", fetch)]
