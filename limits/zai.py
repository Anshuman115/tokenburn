"""Z.ai / GLM coding plan, personal and team. Format from CodexBar and token-monitor (MIT)."""
from time import time

from common import setting

from .common import LimitError, SignInAgain, bearer, key_source, optional, report, request, window

HOSTS = {"zai": "https://api.z.ai", "bigmodel": "https://open.bigmodel.cn"}
QUOTA = "/api/monitor/usage/quota/limit"
UNIT_MINUTES = {1: 1440, 3: 60, 5: 1, 6: 10080}
NO_PLAN = "当前用户不存在coding plan"  # "This user has no coding plan", from bigmodel.cn.


def used_share(limit):
    total, remaining, current = limit.get("usage"), limit.get("remaining"), limit.get("currentValue")
    if total and remaining is not None:
        return max(total - remaining, current or 0) / total
    if total and current is not None:
        return current / total
    return None if limit.get("percentage") is None else limit["percentage"] / 100


def one(limit):
    used = used_share(limit)
    if used is None:
        return None
    if limit["type"] == "TIME_LIMIT":  # A monthly MCP allowance that the reply marks as one minute long.
        name, minutes = "MCP, month", 43200
    else:
        minutes = UNIT_MINUTES.get(limit.get("unit"), 0) * (limit.get("number") or 0)
        name = ("Limit" if not minutes else "Week" if minutes == 10080
                else f"{minutes // 1440} days" if minutes % 1440 == 0 else f"{minutes / 60:g} hours")
    reset = limit.get("nextResetTime")
    if minutes == 300 and reset and reset / 1000 > time() + 18060:  # Sometimes sent hours off; better none.
        reset = None
    return window(name, 1 - used, reset, minutes * 60 or None)


def parse(body, name="Z.ai", account=""):
    if body.get("code") in (401, 403):
        raise SignInAgain("Z.ai refused the key. Check it in the settings")
    if body.get("success") is False or "data" not in body:
        raise LimitError("Z.ai did not return a coding plan for this key")
    data = body["data"]
    limits = [x for x in data.get("limits") or [] if x.get("type") in ("TOKENS_LIMIT", "CREDIT_LIMIT", "TIME_LIMIT")]
    windows = [w for limit in limits if (w := one(limit))]
    if not windows:
        raise LimitError("Z.ai returned no limits for this key")
    windows.sort(key=lambda w: (w["name"] == "MCP, month", w["duration"] or float("inf")))
    plan = data.get("planName") or data.get("level") or ""
    return report(name, windows, account, plan[:1].upper() + plan[1:], "zai")


def cash(token):
    """The pay-as-you-go balance, which only bigmodel.cn has. None if it cannot be read."""
    reply = optional("https://www.bigmodel.cn/api/biz/account/query-customer-account-report", bearer(token), timeout=5)
    if reply.get("success") is not True:
        return None
    return window("Balance", money=f"¥{reply['data']['availableBalance']:,.2f} left")


def fetch(token):
    china = setting("ZAI_REGION") == "china"
    body = request(HOSTS["bigmodel" if china else "zai"] + QUOTA, bearer(token))
    balance = cash(token) if china else None
    if balance and body.get("msg") == NO_PLAN:
        return [report("Z.ai", [balance], logs="zai")]
    result = parse(body)
    if balance:
        result["windows"].append(balance)
    return [result]


def fetch_team(token):
    organization = setting("ZAI_TEAM_ORGANIZATION_ID")
    headers = {**bearer(token), "Bigmodel-Organization": organization, "Bigmodel-Project": setting("ZAI_TEAM_PROJECT_ID")}
    return [parse(request(f"{HOSTS['bigmodel']}{QUOTA}?type=2", headers), "GLM team", organization)]


SOURCES = [
    key_source("zai", "Z.ai coding plan", "ZAI_API_KEY", "A coding plan key from z.ai or bigmodel.cn", fetch,
               optional={"ZAI_REGION": ("Region", {"": "International (z.ai)", "china": "China (bigmodel.cn)"})}),
    key_source("zai-team", "GLM team plan", "ZAI_TEAM_API_KEY", "A team key from bigmodel.cn", fetch_team,
               also={"ZAI_TEAM_ORGANIZATION_ID": "Organization ID", "ZAI_TEAM_PROJECT_ID": "Project ID"}),
]
