"""Sofya credits. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://sofya.co/v1/auth/me", bearer(key))
    free = data.get("is_free_tier")
    # Only the free tier is filled again, and bought credits never are.
    reset = data.get("credits_reset_at") if free else None
    windows = [amount(name, left=data[field], unit="credits", resets_at=at) for name, field, at in (
        ("Available", "credits", reset), ("Plan", "plan_credits", reset), ("Purchased", "purchased_credits", None))
        if data.get(field) is not None]
    if not windows:
        raise LimitError("Sofya sent no credit amounts")
    return [report("Sofya", windows, plan={True: "Free tier", False: "Pay as you go"}.get(free))]


SOURCES = [key_source("sofya", "Sofya", "SOFYA_API_KEY", "A Sofya API key", fetch)]
