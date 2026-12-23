"""Qwen Cloud personal token plan. Format from CodexBar (MIT)."""
import json
import re
from urllib.parse import urlencode

from .alibaba import find
from .common import LimitError, SignInAgain, cookie, key_source, number, report, request, window

SITE = "https://home.qwencloud.com"
API = "zeldaHttp.apikeyMgr./tokenplan/personal/api/v2/usage"
PERIODS = (("per5Hour", "5 hours", 18000), ("per1Week", "Week", 604800), ("per1Month", "Month", None))


def parse(body):
    usage = find(body, {f"{prefix}Percentage" for prefix, _, _ in PERIODS})
    if not usage:
        if re.search("NeedLogin|NotLogined|NO_LOGIN", json.dumps(body)):
            raise SignInAgain("Paste a new Qwen Cloud cookie")
        raise LimitError("Qwen Cloud returned no limits. Only personal token plans are supported")
    # Despite the field's name, 1 is all of it, not 100.
    windows = [window(name, 1 - used, usage.get(f"{prefix}ResetTime"), duration) for prefix, name, duration in PERIODS
               if (used := number(usage.get(f"{prefix}Percentage"))) is not None]
    return report("Qwen Cloud", windows)


def csrf(value):
    """The website copies one cookie into a header. The one of the login comes before the plain one."""
    for name in ("login_aliyunid_csrf", "csrf"):
        if found := re.search(rf"(?:^|;)\s*{name}=([^;]+)", value):
            return {"x-xsrf-token": found[1], "x-csrf-token": found[1]}
    return {}


def fetch(value):
    login = cookie(value)
    headers = {**login, "Referer": f"{SITE}/", "Origin": SITE, "X-Requested-With": "XMLHttpRequest"}
    token = (request(f"{SITE}/tool/user/info.json", headers).get("data") or {}).get("secToken")
    if not token:
        raise SignInAgain("Paste a new Qwen Cloud cookie")
    gateway = {"product": "sfm_bailian", "action": "IntlBroadScopeAspnGateway"}
    cornerstone = {"protocol": "V2", "console": "ONE_CONSOLE", "productCode": "p_efm", "consoleSite": "QWENCLOUD",
                   "domain": "home.qwencloud.com", "xsp_lang": "en-US"}
    form = {**gateway, "sec_token": token, "region": "ap-southeast-1", "language": "en-US",
            "params": json.dumps({"Api": API, "V": "1.0", "Data": {"cornerstoneParam": cornerstone}})}
    headers |= {**csrf(login["Cookie"]), "Content-Type": "application/x-www-form-urlencoded"}
    url = f"https://cs-data.qwencloud.com/data/api.json?{urlencode({**gateway, 'api': API, '_v': 'undefined'})}"
    return [parse(request(url, headers, urlencode(form).encode()))]


SOURCES = [key_source("qwencloud", "Qwen Cloud", "QWEN_CLOUD_COOKIE",
                      "The Cookie header of a signed-in home.qwencloud.com request", fetch)]
