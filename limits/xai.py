"""The xAI API's prepaid balance. Format from CodexBar (MIT)."""
from urllib.parse import quote

from common import setting

from .common import LimitError, amount, bearer, key_source, optional, report, request


def parse(ledger, preview):
    balance = -float(ledger["total"]["val"]) / 100  # In cents, and credit is negative in xAI's ledger.
    windows = [amount("Prepaid credits", left=balance, unit="$")]
    if invoice := preview.get("coreInvoice"):
        due = float(invoice["amountAfterVat"]) - float((invoice.get("prepaidCreditsUsed") or {}).get("val", 0))
        windows.append(amount("After this month's use (estimate)", left=balance - due / 100, unit="$"))
    return report("xAI API", windows, logs="xai")


def fetch(key):
    team = setting("XAI_TEAM_ID")
    if team in (".", ".."):
        raise LimitError("XAI_TEAM_ID must be the team ID the xAI Console shows")
    root = f"https://management-api.x.ai/v1/billing/teams/{quote(team, safe='')}"
    ledger = request(f"{root}/prepaid/balance", bearer(key))
    return [parse(ledger, optional(f"{root}/postpaid/invoice/preview", bearer(key), timeout=5))]


SOURCES = [key_source("xai", "xAI API", "XAI_MANAGEMENT_API_KEY",
                      "A Management key from console.x.ai > Settings > Management Keys", fetch, also={"XAI_TEAM_ID": "Team ID"})]
