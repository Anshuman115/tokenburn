"""Sakana AI subscription windows and balance. Format from CodexBar (MIT)."""
from .common import LimitError, bearer, key_source, report, request, usd, window

PLANS = {"subscription": "Subscription", "subscription_then_payasyougo": "Subscription, then pay-as-you-go",
         "payasyougo": "Pay-as-you-go", "postpaid_invoice": "Postpaid invoice"}


def parse(body):
    mode, windows = body.get("billing_mode"), []
    if mode in ("subscription", "subscription_then_payasyougo"):
        for field, name, duration in (("window_usage", "5 hours", 18000), ("weekly_usage", "Week", 604800)):
            if usage := body.get(field):
                windows.append(window(name, 1 - usage["usage_percent"] / 100, usage.get("reset_at") or None, duration))
    if payg := body.get("pay_as_you_go"):
        windows.append(window("Balance", money=f"{usd(payg['available_amount_micro_usd'] / 1e6)} left"))
    if not windows:
        raise LimitError("Sakana AI returned no limits or balance")
    return report("Sakana AI", windows, plan=PLANS.get(mode))


def fetch(key):
    return [parse(request("https://api.sakana.ai/v1/usage", bearer(key)))]


SOURCES = [key_source("sakana", "Sakana AI", "SAKANA_API_KEY", "A key from console.sakana.ai/api-keys", fetch)]
