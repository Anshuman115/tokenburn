"""Capy organization balances. Format from openusage (MIT)."""
from .common import LimitError, amount, bearer, key_source, report, request, window

INCLUDED = {("review_credits", "credits"): "Reviews", ("machine_minutes", "minutes"): "Machine minutes"}


def balance(name, left, granted, resets_at, unit):
    """More left than was granted includes older or bought credits, so there is no share to show."""
    limit = granted if granted and left <= granted else None
    return amount(name, limit=limit, left=left, unit=unit, resets_at=resets_at if limit else None)


def parse(reply):
    windows = []
    if reply["unlimited"]:
        windows.append(window("Credits", money="Unlimited"))
    elif reply.get("remainingDollars") is not None:
        windows.append(balance("Credits", reply["remainingDollars"], reply.get("grantedDollars"), reply.get("resetsAt"), "$"))
    for item in reply.get("included") or []:
        unit = (item.get("unit") or "").lower()
        name = INCLUDED.get((item["feature"], unit))
        if name and item.get("remaining") is not None:
            windows.append(balance(name, item["remaining"], item.get("granted"), item.get("resetsAt"), unit))
    if not windows:
        raise LimitError("Capy did not report a balance")
    return report("Capy", windows, (reply.get("organization") or {}).get("name"))


def fetch(key):
    return [parse(request("https://api.capy.ai/api/v1/usage/balance", bearer(key)))]


SOURCES = [key_source("capy", "Capy", "CAPY_API_KEY",
                      "A Capy API key that can read the whole organization's usage", fetch)]
