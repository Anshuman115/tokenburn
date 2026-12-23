"""Helmcode Cloud and NaN Builders, which run the same dashboard. Format from CodexBar (MIT)."""
from datetime import datetime, timedelta, timezone

from common import epoch, setting

from .common import LimitError, amount, cookie, key_source, optional, report, request


def fetch(pasted):
    # A pasted cookie does not say which of the two it belongs to, and it must not be tried on both.
    nan = setting("HELMCODE_TENANT") == "nanBuilders"
    domain, name = ("nan.builders", "NaN Builders") if nan else ("helmcode.com", "Helmcode")
    api = f"https://cloud-api.{domain}/api/"
    headers = {**cookie(pasted), "Origin": f"https://cloud.{domain}", "Referer": f"https://cloud.{domain}/dashboard"}
    try:
        credits = request(api + "usage/credits", headers)
    except LimitError as error:
        if error.code != 404:  # 404 is an account without a credit plan.
            raise
        credits = {"enabled": False}
    if credits["enabled"]:
        return [report(name, credit_plan(credits))]
    premium = (optional(api + "billing", headers).get("subscription") or {}).get("premium") is True
    windows = token_caps(request(api + "usage/quota", headers), premium)
    prepaid = {} if nan else optional(api + "billing/credits", headers)
    if (micros := prepaid.get("balanceMicros")) is not None:
        currency = (prepaid.get("currency") or "EUR").upper()
        windows.append(amount("Prepaid balance", left=max(0, micros / 1e6), unit="$" if currency == "USD" else currency))
    return [report(name, windows)]


def credit_plan(credits):
    start, end = epoch(credits.get("periodStart")), epoch(credits.get("periodEnd"))
    windows = [amount("Credits, paused" if credits.get("frozen") else "Credits", credits["usedCredits"],
                      credits["allowanceCredits"], unit="credits", resets_at=end,
                      duration=end - start if start and end else None)]
    if credits.get("packCredits") is not None:
        windows.append(amount("Top-up credits", left=credits["packCredits"], unit="credits"))
    return windows


def token_caps(quota, premium):
    """The older plans. Rows with windowHours are real limits only on a premium plan."""
    month = datetime.fromisoformat(quota["periodStart"][:10]).replace(day=1, tzinfo=timezone.utc)
    next_month = (month + timedelta(days=32)).replace(day=1).timestamp()
    return [amount(row["model"], row["tokensUsed"], row["cap"], unit="tokens", resets_at=row.get("periodEnd") or next_month,
                   duration=hours * 3600 if hours else None)
            for row in quota["models"] if row["cap"] > 0 and ((hours := row.get("windowHours")) is None or premium)]


SOURCES = [key_source("helmcode", "Helmcode", "HELMCODE_COOKIE",
                      "The Cookie header of a signed-in cloud.helmcode.com or cloud.nan.builders request", fetch,
                      optional={"HELMCODE_TENANT": ("Product", {"": "Helmcode", "nanBuilders": "NaN Builders"})})]
