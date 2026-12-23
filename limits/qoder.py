"""Qoder credits. Format from CodexBar and token-monitor (MIT)."""
from common import setting

from .common import BROWSER, LimitError, amount, cookie, key_source, optional, report, request


def field(value, camel, snake):
    """Qoder sends either spelling."""
    return value.get(camel, value.get(snake))


def credits(name, reply, camel, snake):
    quota = field(field(reply, camel, snake) or {}, "quotaSummary", "quota_summary")
    if not quota or not field(quota, "limitValue", "limit_value"):
        return None
    return amount(name, field(quota, "usedValue", "used_value"), field(quota, "limitValue", "limit_value"), unit="credits",
                  resets_at=field(reply, "nextResetAt", "next_reset_at") or None)


def package(reply):
    """The credits a Teams or Enterprise organisation bought, which seats without their own credits spend."""
    usage = reply.get("qoderUsage") or {}
    pack = usage.get("orgResourcePackage") or {}
    if pack.get("available") is False or not pack.get("cap"):
        return None
    return amount("Organization credits", None if pack.get("remaining") is not None else pack["used"], pack["cap"],
                  pack.get("remaining"), "credits", usage.get("refreshAt"))


def fetch(value):
    site = "https://qoder.com.cn" if setting("QODER_REGION") == "china" else "https://qoder.com"
    headers = {**cookie(value), "Origin": site, "Referer": f"{site}/account/usage", "User-Agent": BROWSER,
               "X-Requested-With": "XMLHttpRequest", "Bx-V": "2.5.35"}
    body = request(f"{site}/api/v2/me/usages/big_model_credits", headers)
    team = optional(f"{site}/api/v1/me/organization-shared-usages/big_model_credits", headers)
    body, team = body.get("data") or body, team.get("data") or team
    # Only shared_quota is this member's. organization_pool in the same reply is the whole team's.
    windows = [credits("Credits", body, "totalQuota", "total_quota"),
               credits("Team credits", team or body, "sharedQuota", "shared_quota")]
    if not any(windows):
        windows = [package(optional(f"{site}/sash/api/v2/me/usage", headers))]
    if not any(windows):
        raise LimitError("Qoder returned no credits")
    return [report("Qoder", [w for w in windows if w])]


SOURCES = [key_source("qoder", "Qoder", "QODER_COOKIE", "The Cookie header of a request on qoder.com/account/usage", fetch,
                      optional={"QODER_REGION": ("Region", {"": "International (qoder.com)", "china": "China (qoder.com.cn)"})})]
