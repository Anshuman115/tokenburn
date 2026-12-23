"""Alibaba coding plan, in Model Studio and Bailian. Format from quotio and CodexBar (MIT)."""
import json
from urllib.parse import urlencode

from common import setting

from .common import BROWSER, LimitError, SignInAgain, amount, bearer, key_source, number, report, request

PERIODS = (("per5Hour", "5 hours", 18000), ("perWeek", "Week", 604800), ("perBillMonth", "Month", None))
ACTION = "zeldaEasy.broadscope-bailian.codingPlan.queryCodingPlanInstanceInfoV2"


def find(value, keys):
    """The first object, at any depth, that has one of the keys. The console also nests JSON inside strings."""
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        value = json.loads(value)
    if isinstance(value, dict):
        if keys & value.keys():
            return value
        value = list(value.values())
    if isinstance(value, list):
        return next(filter(None, (find(v, keys) for v in value)), None)
    return None


def parse(body):
    code = str(body.get("code"))
    if code in ("401", "403") or "login" in f"{code} {body.get('message')}".lower():
        raise SignInAgain("Alibaba refused the key. Check it and its region")
    plan, places = {}, body
    if holder := find(body, {"codingPlanInstanceInfos"}):
        plans = holder["codingPlanInstanceInfos"]
        plan = next((p for p in plans if p.get("status", "VALID").upper() in ("VALID", "ACTIVE")), None)
        if plan is None:
            raise LimitError("This Alibaba account has no active coding plan")
        # The counters are inside the plan or beside the list. Those of an expired plan must not be used.
        places = [plan, {key: value for key, value in holder.items() if key != "codingPlanInstanceInfos"}]
    quota = find(places, {f"{prefix}TotalQuota" for prefix, _, _ in PERIODS}) or {}
    windows = []
    for prefix, name, duration in PERIODS:
        used, total = number(quota.get(f"{prefix}UsedQuota")), number(quota.get(f"{prefix}TotalQuota"))
        if used is not None and total:
            windows.append(amount(name, used, total, unit="requests", duration=duration,
                                  resets_at=quota.get(f"{prefix}QuotaNextRefreshTime")))
    if not windows:
        raise LimitError("Alibaba returned no coding plan for this key")
    return report("Alibaba coding plan", windows, plan=plan.get("planName") or plan.get("instanceName"))


def fetch(key):
    if setting("ALIBABA_CODING_PLAN_REGION") == "china":
        host, region = "https://bailian.console.aliyun.com", "cn-beijing"
        page, commodity = f"{host}/{region}/?tab=model", "sfm_codingplan_public_cn"
    else:
        host, region = "https://modelstudio.console.alibabacloud.com", "ap-southeast-1"
        page, commodity = f"{host}/{region}/?tab=coding-plan", "sfm_codingplan_public_intl"
    query = urlencode({"action": ACTION, "product": "broadscope-bailian", "api": "queryCodingPlanInstanceInfoV2",
                       "currentRegionId": region})
    headers = {**bearer(key), "x-api-key": key, "X-DashScope-API-Key": key, "Origin": host, "Referer": page,
               "User-Agent": BROWSER}
    body = {"queryCodingPlanInstanceInfoRequest": {"commodityCode": commodity}}
    return [parse(request(f"{host}/data/api.json?{query}", headers, body))]


SOURCES = [key_source("alibaba", "Alibaba coding plan", "ALIBABA_CODING_PLAN_API_KEY",
                      "A coding plan key from Model Studio or Bailian", fetch,
                      optional={"ALIBABA_CODING_PLAN_REGION": ("Region", {"": "International (Model Studio)", "china": "China (Bailian)"})})]
