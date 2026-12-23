"""FLORA workspace balance and spend. Format from CodexBar (MIT)."""
import re
from datetime import datetime, timezone

from common import setting

from .common import LimitError, amount, bearer, key_source, report, request, usd, window

PERIODS = {"month": " a month", "all_time": " in total"}


def fetch(key):
    workspace = setting("FLORA_WORKSPACE_ID").strip()
    if not re.fullmatch(r"ws_[A-Za-z0-9]+", workspace):
        raise LimitError("The FLORA workspace ID must start with ws_")
    today = datetime.now(timezone.utc).date()
    data = request(f"https://app.flora.ai/api/v1/workspaces/{workspace}/usage"
                   f"?start_date={today.replace(day=1)}&end_date={today}", bearer(key))
    currency = data.get("currency") or "USD"
    unit = "$" if currency == "USD" else currency
    windows = [amount("Balance", left=data["available_cost"], unit=unit)]
    member = data.get("member_limit") or {}
    # The balance is this member's own only for "caller". Otherwise it is the whole workspace's.
    if data.get("balance_scope") == "caller" and member.get("limit_cost") is not None:
        cap = usd(member["limit_cost"]) if unit == "$" else f"{member['limit_cost']:,.2f} {unit}"
        windows.append(window("Member limit", money=cap + PERIODS.get(member.get("period"), "")))
    spend = data.get("spend") or {}
    if spend.get("status") == "available":
        windows.append(amount("Month", spend["total_cost"], unit=unit))
    return [report("FLORA", windows)]


SOURCES = [key_source("flora", "FLORA", "FLORA_API_KEY", "A FLORA API key with billing permission", fetch,
                      also={"FLORA_WORKSPACE_ID": "Workspace ID (ws_...)"})]
