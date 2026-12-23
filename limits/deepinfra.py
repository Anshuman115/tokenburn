"""DeepInfra balance and spend. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request, usd, window

API = "https://api.deepinfra.com/payment"


def parse(checklist, usage):
    recent = max(0, checklist["recent"])
    # A negative Stripe balance is prepaid money. Spend that is not yet billed comes off it.
    owed = checklist["stripe_balance"] + recent
    months = usage["months"]
    spent = max(0, months[-1]["total_cost"]) / 100 if months else recent  # This reply is in cents, the other in dollars.
    windows = []
    if checklist.get("suspended"):
        reason = checklist.get("suspend_reason")
        windows.append(window("Account", 0, money=f"Suspended: {reason}" if reason else "Suspended"))
    windows.append(window("Balance", money=f"{usd(abs(owed))} {'owed' if owed > 0 else 'left'}"))
    if (checklist.get("limit") or 0) > 0:
        windows.append(amount("Spending limit", recent, checklist["limit"], unit="$"))
    windows.append(window("Month", money=f"{usd(spent)} spent"))
    return report("DeepInfra", windows, logs="deepinfra")


def fetch(key):
    return [parse(request(f"{API}/checklist?compute_owed=true", bearer(key)),
                  request(f"{API}/usage?from=current", bearer(key)))]


SOURCES = [key_source("deepinfra", "DeepInfra", "DEEPINFRA_API_KEY", "An API key from deepinfra.com", fetch)]
