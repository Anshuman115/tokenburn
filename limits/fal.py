"""fal balance. Format from CodexBar (MIT)."""
import re

from .common import LimitError, amount, key_source, report, request


def fetch(key):
    data = request("https://api.fal.ai/v1/account/billing?expand=credits", {"Authorization": f"Key {key}"})
    credits = data.get("credits")
    if not credits:
        raise LimitError("fal did not return the credit balance this time")
    currency = credits.get("currency") or ""
    unit = currency if re.fullmatch("[A-Z]{3}", currency) and currency != "USD" else "$"
    return [report("fal", [amount("Balance", left=float(credits["current_balance"]), unit=unit)], data.get("username"))]


SOURCES = [key_source("fal", "fal", "FAL_KEY", "A fal key with billing read permission, from the fal dashboard", fetch)]
