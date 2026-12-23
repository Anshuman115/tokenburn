"""Parallel balance. Format from CodexBar (MIT)."""
from .common import LimitError, amount, cookie, key_source, report, request, usd, window

SITE = "https://platform.parallel.ai"


def fetch(pasted):
    reply = request(SITE + "/api/rpc/billing/payments/refresh-balance", {**cookie(pasted), "Origin": SITE}, {})
    if reply["kind"] != "ok":
        raise LimitError("Parallel refused the request")
    windows = [amount("Balance", left=reply["data"]["balance"] / 100, unit="$")]  # Both amounts are cents.
    if pending := reply["data"].get("pendingDebitBalanceCents"):
        windows.append(window("Pending debit", money=usd(pending / 100)))
    return [report("Parallel", windows)]


SOURCES = [key_source("parallel", "Parallel", "PARALLEL_COOKIE",
                      "The Cookie header of a signed-in platform.parallel.ai request", fetch)]
