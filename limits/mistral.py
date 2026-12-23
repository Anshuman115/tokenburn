"""Mistral monthly budgets. Format from CodexBar (MIT)."""
from .common import LimitError, key_source, report, request, window


def parse(reply):
    windows = []
    for key, name in (("api_budget", "API budget"), ("vibe_budget", "Vibe budget")):
        if (budget := reply.get(key)) and budget["initial_budget"] > 0:
            used, limit = budget["usage_percentage"] / 100, budget["initial_budget"]
            money = f"{used * limit:,.2f} of {limit:,.2f} {budget['currency']}"
            windows.append(window(name, 1 - used, budget.get("reset_at"), money=money))
    if not windows:
        raise LimitError("Mistral sent no budget")
    return report("Mistral", windows, logs="mistral")


def fetch(key):
    return [parse(request("https://api.mistral.ai/v1/billing/budget", {"x-api-key": key}))]


SOURCES = [key_source("mistral", "Mistral", "MISTRAL_API_KEY",
                      "An API key from console.mistral.ai with the see_org_inference_usage right", fetch)]
