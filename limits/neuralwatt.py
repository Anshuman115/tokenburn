"""NeuralWatt balance, energy plan and key allowance. Format from CodexBar and oh-my-pi (MIT)."""
from common import epoch

from .common import LimitError, amount, bearer, key_source, number, report, request, usd, window


def energy(name, quota, resets_at, duration=None):
    used, included, left = (number(quota.get(f"kwh_{field}")) for field in ("used", "included", "remaining"))
    if not included or (used is None and left is None):
        return None
    return amount(name, used, included, left, "kWh", resets_at, duration)


def parse(reply):
    balance = reply["balance"]
    left, total, used = (number(balance.get(key)) for key in ("credits_remaining_usd", "total_credits_usd", "credits_used_usd"))
    if left is None and (total is None or used is None):
        raise LimitError("NeuralWatt sent no balance")
    windows = [window("Balance", money=f"{usd(max(0, total - used) if left is None else left)} left")]
    plan = reply.get("subscription") or {}
    if plan.get("kwh_reset_date"):  # A yearly plan gets its energy each month, so its period does not say when.
        windows.append(energy("Energy", plan, plan["kwh_reset_date"]))
    else:
        start, end = epoch(plan.get("current_period_start")), epoch(plan.get("current_period_end"))
        windows.append(energy("Energy", plan, end, end - start if start and end else None))
    free = reply.get("daily_free_energy") or {}
    windows.append(energy("Free energy, daily", free, free.get("reset_at"), 86400))
    if allowance := (reply.get("key") or {}).get("allowance"):
        name = f"Key allowance, {allowance['period']}" if allowance.get("period") else "Key allowance"
        windows.append(window(name, 0, money="Blocked") if allowance.get("blocked") else
                       amount(name, number(allowance.get("spent_usd")), number(allowance["limit_usd"]),
                              number(allowance.get("remaining_usd")), "$"))
    month = number(((reply.get("usage") or {}).get("current_month") or {}).get("cost_usd"))
    if month is not None:
        windows.append(window("Month", money=f"{usd(month)} spent"))
    return report("NeuralWatt", [w for w in windows if w], plan=(plan.get("plan") or "").replace("_", " ").title())


def fetch(key):
    return [parse(request("https://api.neuralwatt.com/v1/quota", bearer(key)))]


SOURCES = [key_source("neuralwatt", "NeuralWatt", "NEURALWATT_API_KEY", "An API key from neuralwatt.com", fetch)]
