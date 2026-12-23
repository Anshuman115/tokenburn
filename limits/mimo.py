"""Xiaomi MiMo token plan. Format from CodexBar (MIT)."""
from common import setting, utc

from .common import LimitError, amount, bearer, key_source, report, request


def parse(body):
    quota, period = body["quota"], body.get("period") or {}
    if not quota["total_credits"]:
        raise LimitError("This MiMo key has no token plan")
    start, end = (utc(period[key]) if period.get(key) else None for key in ("start_at", "end_at"))
    credits = amount("Credits", quota["used_credits"], quota["total_credits"], unit="credits", resets_at=end,
                     duration=end - start if start and end else None)
    return report("Xiaomi MiMo", [credits], plan=body.get("plan_code"))


def fetch(key):
    region = "sgp" if setting("MIMO_REGION") == "singapore" else "cn"
    return [parse(request(f"https://token-plan-{region}.xiaomimimo.com/v1/platform/token_plan", bearer(key)))]


SOURCES = [key_source("mimo", "Xiaomi MiMo", "MIMO_API_KEY", "A token plan key from the MiMo console", fetch,
                      optional={"MIMO_REGION": ("Region", {"": "China", "singapore": "Singapore"})})]
