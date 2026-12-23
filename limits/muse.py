"""Muse Code limits of each dev.meta.ai team. Format from CodexBar (MIT)."""
from time import time

from .common import LimitError, cookie, each, key_source, number, report, request, window

TEAMS = "https://dev.meta.ai/api/portal/teams"


def fetch(pasted):
    headers = cookie(pasted, "llama_dev_sess")

    def check(team):
        quota = request(f"{TEAMS}/{int(team['team_id'])}/subscription-quota", headers).get("subscription_quota")
        return [read(team.get("team_name") or str(team["team_id"]), quota or {})]

    return each(request(TEAMS, headers)["teams"], check)


def read(team, quota):
    """Amounts are weighted token counts, as decimal strings. A reading from a past week is no longer true."""
    used, limit, week_used, week_limit = (number(quota.get(key)) for key in (
        "window_weighted_used", "window_weighted_limit", "weekly_weighted_used", "weekly_weighted_limit"))
    now, reset, week_reset = time(), quota.get("window_resets_at"), quota.get("weekly_resets_at") or 0
    if not limit or not week_limit or week_reset <= now or (used and not reset):
        raise LimitError(f"Muse Code has no current reading for {team}")
    if not reset or reset <= now:  # An idle window has no reset time, and usage does not carry into the next one.
        used, reset = 0, None
    seconds = quota["window_duration_secs"]
    return report("Muse Code", [window(f"{seconds / 3600:g} hours", 1 - used / limit, reset, seconds),
                                window("Week", 1 - week_used / week_limit, week_reset, 604800)],
                  team, quota.get("tier"), "meta")


SOURCES = [key_source("muse", "Muse Code", "MUSE_COOKIE", "The llama_dev_sess cookie from a signed-in dev.meta.ai", fetch)]
