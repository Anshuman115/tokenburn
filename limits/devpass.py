"""DevPass (LLM Gateway) credits, in dollars. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, number, report, request


def fetch(key):
    data = request("https://api.llmgateway.io/v1/key", bearer(key))["data"]
    plan, windows = data["devPlan"], []
    if plan != "none":
        windows = [amount("Billing cycle", number(data["devPlanCreditsUsed"]), number(data["devPlanCreditsLimit"]), unit="$"),
                   amount("Premium week", number(data["devPlanPremiumCreditsUsed"]),
                          number(data["devPlanPremiumWeeklyLimit"]), unit="$",
                          resets_at=data.get("devPlanPremiumWeekResetsAt"), duration=604800)]
    windows.append(amount("API key, all time", number(data["usage"]), number(data["limit"]), unit="$"))
    return [report("DevPass", windows, plan="Pay as you go" if plan == "none" else plan.capitalize())]


SOURCES = [key_source("devpass", "DevPass", "DEVPASS_API_KEY", "A DevPass (LLM Gateway) API key", fetch)]
