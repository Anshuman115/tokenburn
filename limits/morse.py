"""Morse balance and key limit. Format from CodexBar (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://inference.trymorse.ai/v1/key", bearer(key))
    windows = []  # Amounts are millionths of a dollar. A key with its own limit may not see the account.
    if (balance := (data.get("account") or {}).get("balance_micros")) is not None:
        windows.append(amount("Balance", left=balance / 1e6, unit="$"))
    if limit := data.get("spend_limit"):
        windows.append(amount("Key limit", limit["spent_micros"] / 1e6, limit["limit_micros"] / 1e6, unit="$",
                              resets_at=None if limit.get("reset") == "never" else limit.get("resets_at")))
    if not windows:
        raise LimitError("Morse sent neither a balance nor a key limit")
    return [report("Morse", windows)]


SOURCES = [key_source("morse", "Morse", "MORSE_API_KEY", "An API key from Morse", fetch)]
