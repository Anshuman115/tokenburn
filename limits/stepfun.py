"""StepFun step plan. Format from token-monitor and CodexBar (MIT)."""
import re

from common import setting

from .common import BROWSER, LimitError, SignInAgain, claims, key_source, number, optional, report, request, window

DEFAULT_DEVICE = "c8a1002d2c457e758785a9979832217c7c0b884c"


def token_of(text):
    """The Oasis-Token of a pasted Cookie header, or the bare token."""
    found = re.search(r"(?:^|[;:\s])Oasis-Token=([^;]+)", text)
    return (found[1] if found else text).strip()


def device_of(token):
    """The token is an access and a refresh JWT joined by three dots. The console takes the default id if neither has one."""
    return next((id for half in reversed(token.split("...")) if (id := claims(half).get("device_id"))), DEFAULT_DEVICE)


def credit_left(body):
    """The share left of a plan that is counted in credits, or None. The international site has the rates at the top level."""
    plan = body.get("plan_credit_rate_limit") or {}
    buckets = [(number(b.get("credit_total")) or 0, number(b.get("credit_residual")) or 0)
               for b in plan.get("credit_buckets") or []]
    if buckets and all(total > 0 and 0 <= left <= total for total, left in buckets):
        return sum(left for _, left in buckets) / sum(total for total, _ in buckets)
    rates = (number(level.get(key)) for key in ("subscription_credit_left_rate", "topup_credit_left_rate")
             for level in (plan, body))
    return next((rate for rate in rates if rate is not None), None)


def parse(body, plan=""):
    if body.get("status") != 1:
        if re.search("auth|token|login|登录", f"{body.get('message')} {body.get('desc')}", re.I):
            raise SignInAgain("Paste a new StepFun token")
        raise LimitError("StepFun did not return the limits")
    five_hours, week = (number(body.get(f"{span}_usage_reset_time")) or None for span in ("five_hour", "weekly"))
    left = None if five_hours or week else credit_left(body)
    if left is not None:
        reset = next((level["subscription_credit_reset_time"] for level in (body.get("plan_credit_rate_limit") or {}, body)
                      if number(level.get("subscription_credit_reset_time"))), None)
        return report("StepFun", [window("Credits", left, reset)], plan=plan)
    return report("StepFun", [window("5 hours", number(body["five_hour_usage_left_rate"]), five_hours, 18000),
                              window("Week", number(body["weekly_usage_left_rate"]), week, 604800)], plan=plan)


def fetch(pasted):
    token = token_of(pasted)
    device = device_of(token)
    site, app = ("ai", "20700") if setting("STEPFUN_REGION") == "international" else ("com", "10300")
    api = f"https://platform.stepfun.{site}/api/step.openapi.devcenter.Dashboard"
    headers = {"oasis-appid": app, "oasis-platform": "web", "oasis-webid": device, "User-Agent": BROWSER,
               "Cookie": f"Oasis-Token={token}; Oasis-Webid={device}"}
    limits = request(f"{api}/QueryStepPlanRateLimit", headers, {})
    plan = optional(f"{api}/GetStepPlanStatus", headers, {}).get("subscription") or {}
    return [parse(limits, plan.get("name"))]


SOURCES = [key_source("stepfun", "StepFun", "STEPFUN_COOKIE", "The Oasis-Token cookie from platform.stepfun.com", fetch,
                      optional={"STEPFUN_REGION": ("Region", {"": "China (stepfun.com)", "international": "International (stepfun.ai)"})})]
