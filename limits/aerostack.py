"""Aerostack AI tokens this month. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(token):
    data = request("https://api.aerostack.dev/api/billing/usage", bearer(token))
    tokens = data["usage"]["ai_tokens"]
    return [report("Aerostack", [amount("Month", tokens["used"], tokens.get("limit"), unit="tokens")], plan=data.get("tier"))]


SOURCES = [key_source("aerostack", "Aerostack", "AEROSTACK_TOKEN", "An Aerostack account JWT, not an agent endpoint key",
                      fetch)]
