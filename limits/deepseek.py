"""DeepSeek balance. Format from token-monitor, quotio and CodexBar (MIT)."""
from .common import LimitError, bearer, key_source, report, request, window

SIGNS = {"USD": "$", "CNY": "¥"}


def parse(body):
    """An account can hold dollars and yuan. Every balance with money is shown, or the first if there is none."""
    rows = body.get("balance_infos")
    if not rows:
        raise LimitError("DeepSeek returned no balance")
    funded = [row for row in rows if float(row["total_balance"]) > 0] or rows[:1]
    return report("DeepSeek", [window("Balance", money=f"{SIGNS[row['currency']]}{float(row['total_balance']):,.2f} left")
                               for row in funded], logs="deepseek")


def fetch(key):
    return [parse(request("https://api.deepseek.com/user/balance", bearer(key)))]


SOURCES = [key_source("deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "A key from platform.deepseek.com", fetch)]
