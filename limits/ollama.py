"""Ollama Cloud balance. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, number, report, request, usd, window


def parse(reply):
    windows, included = [], reply.get("included") or {}
    if included.get("session") or included.get("weekly"):  # The older plans, in percentages.
        for key, name, duration in (("session", "5 hours", 18000), ("weekly", "Week", 604800)):
            if quota := included.get(key):
                windows.append(window(name, quota["remaining_percent"] / 100, quota.get("resets_at"), duration))
    elif included and number(included["allowance_usd"]) > 0:
        windows.append(amount("Month", limit=number(included["allowance_usd"]), left=number(included["balance_usd"]), unit="$",
                              resets_at=(included.get("period") or {}).get("until")))
    if purchased := reply.get("purchased"):
        windows.append(window("Credits", money=f"{usd(number(purchased['balance_usd']))} left"))
    if not windows:
        raise LimitError("Ollama sent no balance")
    return report("Ollama Cloud", windows, logs="ollama-cloud")


def fetch(key):
    return [parse(request("https://ollama.com/api/balance", bearer(key)))]


SOURCES = [key_source("ollama", "Ollama Cloud", "OLLAMA_API_KEY", "An API key from ollama.com/settings/keys", fetch)]
