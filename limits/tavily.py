"""Tavily credits. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://api.tavily.com/usage", bearer(key))
    account, own = data["account"], data["key"]
    windows = [amount("Plan", account["plan_usage"], account["plan_limit"], unit="credits"),
               amount("API key", own["usage"], own["limit"], unit="credits")]  # A limit of null is no limit.
    if account.get("paygo_usage") is not None:
        windows.append(amount("Pay as you go", account["paygo_usage"], account.get("paygo_limit"), unit="credits"))
    return [report("Tavily", windows, plan=account.get("current_plan"))]


SOURCES = [key_source("tavily", "Tavily", "TAVILY_API_KEY", "An API key from app.tavily.com", fetch)]
