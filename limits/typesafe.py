"""TypeSafe balance and credits, in dollars. Format from CodexBar (MIT)."""
from datetime import datetime

from .common import BROWSER, amount, cookie, key_source, report, request

SITE = "https://console.typesafe.ai"


def fetch(pasted):
    # The console refuses a request that does not look as if its own page made it.
    headers = {**cookie(pasted), "Origin": SITE, "Referer": SITE + "/billing", "Sec-Fetch-Site": "same-origin",
               "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty", "User-Agent": BROWSER}
    billing = request(SITE + "/api/billing/overview", headers)["billing"]
    windows = [amount("Balance", left=billing["balance"], unit="$"),
               amount(billing.get("cycleLabel") or "This cycle", billing["spent"], unit="$")]
    for credit in billing.get("credits") or []:
        if credit["remaining"] > 0:
            end = datetime.fromisoformat(credit["expiresAt"])
            windows.append(amount(f"Credit until {end.day} {end:%b}", left=credit["remaining"], limit=credit["amount"], unit="$"))
    plan = (billing.get("plan") or "").removesuffix("_plan").replace("_", " ").title()
    return [report("TypeSafe", windows, plan=plan)]


SOURCES = [key_source("typesafe", "TypeSafe", "TYPESAFE_COOKIE",
                      "The Cookie header of a signed-in console.typesafe.ai request", fetch)]
