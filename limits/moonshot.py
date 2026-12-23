"""Moonshot open platform balance. Format from CodexBar and quotio (MIT)."""
from common import setting

from .common import LimitError, bearer, key_source, report, request, window


def parse(body, sign):
    if body.get("code") != 0 or not body.get("status"):
        raise LimitError("Moonshot refused the balance request")
    data = body["data"]
    text = f"{sign}{data['available_balance']:,.2f} left"
    if data.get("cash_balance", 0) < 0:
        text += f", {sign}{-data['cash_balance']:,.2f} owed"
    return report("Moonshot", [window("Balance", money=text)], logs="moonshot")


def fetch(key):
    site, sign = ("cn", "¥") if setting("MOONSHOT_REGION") == "china" else ("ai", "$")
    return [parse(request(f"https://api.moonshot.{site}/v1/users/me/balance", bearer(key)), sign)]


SOURCES = [key_source("moonshot", "Moonshot", "MOONSHOT_API_KEY", "A key from platform.moonshot.ai or platform.moonshot.cn",
                      fetch, optional={"MOONSHOT_REGION": ("Region", {"": "International (moonshot.ai)", "china": "China (moonshot.cn)"})})]
