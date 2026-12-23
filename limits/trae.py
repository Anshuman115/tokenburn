"""Trae CN credits. Format from token-monitor and CodexBar (MIT)."""
from .common import BROWSER, LimitError, SignInAgain, amount, cookie, key_source, read_reply, report, request

API = "https://api.trae.cn"


def signed_in(reply):
    """Trae answers with HTTP 200 and code 1001, as JSON, when the login has expired."""
    body = read_reply(reply)
    if body.get("code") == 1001:
        raise SignInAgain("Sign in at trae.cn again and paste a new value")
    return body


def credits(used, total, plan=""):
    if not total:
        raise LimitError("This Trae account has no credits")
    return report("Trae CN", [amount("Credits", used, total, unit="credits")], plan=plan)


def parse_web(body):
    summary = body.get("usage_summary") or {}
    if body.get("is_credits_billing") is not True or "total_amount" not in summary:
        raise LimitError("Trae returned no credit summary")
    # Group 0 is the subscription. The others are bonus and bought packs.
    plan = next((pack.get("display_desc") for pack in body.get("user_entitlement_pack_list") or []
                 if pack.get("group_type") == 0 and pack.get("status", 1) == 1), "")
    return credits(float(summary["consumed_amount"]), float(summary["total_amount"]), plan)


def parse_packs(body):
    total = used = 0
    for pack in body["user_entitlement_pack_list"]:
        quota = (pack.get("entitlement_base_info") or {}).get("quota") or {}
        spent = (pack.get("usage") or {}).get("credits_amount")
        if "credits_limit" in quota:
            total += quota["credits_limit"]
            used += spent or 0
        elif not quota or spent is not None:  # Anything else without a limit is a feature, not a balance.
            raise LimitError("Trae sent a credit pack without a limit, so the total is unknown")
    return credits(used, total)


def fetch_cookie(value):
    headers = {**cookie(value), "Origin": "https://www.trae.cn", "Referer": "https://www.trae.cn/", "User-Agent": BROWSER}
    # A short token made from the session for this one check. The session itself is not changed.
    token = request(f"{API}/cloudide/api/v3/common/GetUserToken", headers, {}, read=signed_in)["Result"]["Token"]
    headers["Authorization"] = f"Cloud-IDE-JWT {token}"
    body = {"require_usage": True, "full_data": True}
    return [parse_web(request(f"{API}/trae/api/v2/pay/user_current_entitlement_list", headers, body, read=signed_in))]


def fetch_token(token):
    headers = {"Authorization": f"Cloud-IDE-JWT {token.removeprefix('Cloud-IDE-JWT ')}", "X-User-Region": "CN"}
    return [parse_packs(request(f"{API}/trae/api/v2/pay/ide_user_ent_usage", headers, {}, read=signed_in))]


SOURCES = [key_source("trae-cn", "Trae CN", "TRAE_CN_COOKIE",
                      "The Cookie header of a signed-in api.trae.cn request from trae.cn/dashboard", fetch_cookie),
           key_source("trae-cn-token", "Trae CN (IDE token)", "TRAE_CN_ACCESS_TOKEN",
                      "The Cloud-IDE-JWT token of a signed-in Trae CN request", fetch_token)]
