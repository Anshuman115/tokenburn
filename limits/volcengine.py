"""Doubao coding and agent plans on Volcengine Ark. Format from quotio, CodexBar and token-monitor (MIT)."""
import hashlib
import hmac
from datetime import datetime, timezone

from common import setting

from .common import LimitError, amount, key_source, optional, read_reply, report, request, window

HOST = "open.volcengineapi.com"
CONTENT_TYPE = "application/x-www-form-urlencoded; charset=utf-8"
SIGNED = "content-type;host;x-content-sha256;x-date"
CODING = {"session": ("5 hours", 18000), "weekly": ("Week", 604800), "monthly": ("Month", None)}
# AFPDaily is left out, as Volcengine's own CLI does.
AGENT = (("AFPFiveHour", "Agent, 5 hours", 18000), ("AFPWeekly", "Agent, week", 604800), ("AFPMonthly", "Agent, month", None))


def sign(action, key_id, secret, region, now):
    """Headers for an empty POST, signed the Volcengine way (close to AWS version 4)."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    day, empty = stamp[:8], hashlib.sha256(b"").hexdigest()
    canonical = "\n".join(["POST", "/", f"Action={action}&Version=2024-01-01", f"content-type:{CONTENT_TYPE}",
                           f"host:{HOST}", f"x-content-sha256:{empty}", f"x-date:{stamp}", "", SIGNED, empty])
    scope = f"{day}/{region}/ark/request"
    text = "\n".join(["HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = secret.encode()
    for part in (day, region, "ark", "request"):
        key = hmac.digest(key, part.encode(), "sha256")
    signature = hmac.new(key, text.encode(), "sha256").hexdigest()
    return {"Content-Type": CONTENT_TYPE, "X-Date": stamp, "X-Content-Sha256": empty,
            "Authorization": f"HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={SIGNED}, Signature={signature}"}


def result(reply):
    body = read_reply(reply)
    if error := (body.get("ResponseMetadata") or {}).get("Error"):
        raise LimitError(f"Volcengine refused the request ({error.get('Code', 'unknown')})")
    return body.get("Result") or {}


def coding_windows(data):
    windows = []
    for quota in data.get("QuotaUsage") or []:
        if quota["Level"] in CODING:
            name, duration = CODING[quota["Level"]]
            reset = quota.get("ResetTimestamp") or 0  # 0 or -1 if the window has not started.
            windows.append(window(name, 1 - quota["Percent"] / 100, reset if reset > 0 else None, duration))
    return windows


def agent_windows(data):
    return [amount(name, row.get("Used") or 0, row["Quota"], resets_at=row.get("ResetTime") or None, duration=duration)
            for field, name, duration in AGENT if (row := data.get(field)) and row.get("Quota")]


def fetch(key_id):
    def ask(how, action):
        headers = sign(action, key_id, setting("VOLCENGINE_SECRET_ACCESS_KEY"), setting("VOLCENGINE_REGION", "cn-beijing"),
                       datetime.now(timezone.utc))
        return how(f"https://{HOST}/?Action={action}&Version=2024-01-01", headers, b"", "POST", read=result)

    windows = coding_windows(ask(request, "GetCodingPlanUsage"))
    try:
        windows += agent_windows(ask(optional if windows else request, "GetAFPUsage"))
    except LimitError as error:
        if error.code not in (403, 404):  # What an account without an agent plan gets.
            raise
    if not windows:
        raise LimitError("This Volcengine account has no coding or agent plan")
    return [report("Doubao", windows)]


SOURCES = [key_source("volcengine", "Doubao / Volcengine plan", "VOLCENGINE_ACCESS_KEY_ID",
                      "An access key from the Volcengine console", fetch,
                      also={"VOLCENGINE_SECRET_ACCESS_KEY": "Secret key"},
                      optional={"VOLCENGINE_REGION": 'Region, if not "cn-beijing"'})]
