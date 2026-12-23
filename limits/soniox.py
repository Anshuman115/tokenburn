"""Soniox monthly budget and balance. Format from CodexBar (MIT)."""
from datetime import datetime, timedelta

from .common import amount, bearer, key_source, report, request

API = "https://api.soniox.com/v1/organization/"


def fetch(key):
    balance, monthly = request(API + "balance", bearer(key)), request(API + "usage/monthly", bearer(key))
    start = datetime.fromisoformat(f"{monthly['month']}-01T00:00:00+00:00")
    end = (start + timedelta(days=32)).replace(day=1)
    windows = [amount("Month", float(monthly["usage_usd"]), float(monthly["monthly_budget_usd"]), unit="$",
                      resets_at=end.timestamp(), duration=(end - start).total_seconds())]
    if not balance["invoice_billing_enabled"]:
        windows.append(amount("Balance", left=float(balance["available_balance_usd"]), unit="$"))
    return [report("Soniox", windows)]


SOURCES = [key_source("soniox", "Soniox", "SONIOX_ORG_API_KEY", "An organization API key from the Soniox console", fetch)]
