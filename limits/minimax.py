"""MiniMax coding and token plan. Format from token-monitor, CodexBar and tokscale (MIT)."""
from common import setting

from .common import LimitError, RateLimited, SignInAgain, amount, bearer, key_source, number, report, request, window

HOSTS = {"global": "https://api.minimax.io", "china": "https://api.minimaxi.com"}
PATHS = ("/v1/token_plan/remains", "/v1/api/openplatform/coding_plan/remains")


def one(row, prefix, name, resets_at, duration):
    # Despite its name, usage_count is what remains.
    percent, total, left = (number(row.get(f"{prefix}_{field}")) for field in ("remaining_percent", "total_count", "usage_count"))
    if percent is not None:
        # Status 3 at 100% is a placeholder for a window the plan does not have.
        placeholder = row.get(f"{prefix}_status") == 3 and percent >= 100
        return None if placeholder else window(name, percent / 100, resets_at or None, duration)
    if total and left is not None:
        return amount(name, limit=total, left=left, unit="requests", resets_at=resets_at or None, duration=duration)
    return None


def parse(body):
    status = body.get("base_resp") or {}
    if status.get("status_code") == 1004 or (status.get("status_msg") or "").lower() == "invalid api key":
        raise SignInAgain("MiniMax refused the key. Check it and its region")
    if status.get("status_code"):
        raise LimitError("MiniMax did not return a plan for this key")
    data = body.get("data") or body
    rows = data.get("model_remains") or []
    row = next((r for r in rows if r.get("model_name") == "general"),
               next((r for r in rows if number(r.get("current_interval_total_count"))), {}))
    windows = [one(row, "current_interval", "5 hours", row.get("end_time"), 18000),
               one(row, "current_weekly", "Week", row.get("weekly_end_time"), 604800)]
    if not any(windows):
        raise LimitError("MiniMax returned no plan limits")
    return report("MiniMax", [w for w in windows if w], plan=data.get("current_subscribe_title"), logs="minimax")


def fetch(key):
    """A key works only in its own region, and a coding plan key may be refused at the token plan address."""
    region, failure = setting("MINIMAX_REGION"), None
    for host in [HOSTS[region]] if region in HOSTS else HOSTS.values():
        for path in PATHS:
            try:
                return [parse(request(host + path, bearer(key)))]
            except RateLimited:
                raise
            except LimitError as error:
                failure = failure or error
    raise failure


SOURCES = [key_source("minimax", "MiniMax plan", "MINIMAX_API_KEY",
                      "A token plan or coding plan key from platform.minimax.io or platform.minimaxi.com", fetch,
                      optional={"MINIMAX_REGION": ("Region", {"": "Try both", "global": "International", "china": "China"})})]
