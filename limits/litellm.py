"""Spend and budgets of a key on a LiteLLM gateway. Format from CodexBar and oh-my-pi (MIT)."""
from datetime import datetime, timezone
from urllib.parse import quote

from common import utc

from .common import LimitError, address, amount, bearer, key_source, optional, report, request, usd, window


def spent(name, row):
    """The spend of a key, a person or a team, with its budget if it has one."""
    reset = row.get("budget_reset_at")
    return amount(name, row.get("spend") or 0, row.get("max_budget"), unit="$", resets_at=utc(reset) if reset else None)


def member_budget(url, headers, user_id, team):
    """What this person may spend in the team, or None. The parts can be in the user's reply or only in the team's."""
    def mine(rows):
        return next((row for row in rows or [] if row["user_id"] == user_id
                     and row.get("team_id") in (None, team["team_id"])), {})

    row = mine(team.get("team_memberships"))
    budget, spend = row.get("litellm_budget_table") or {}, row.get("spend")
    if spend is None or not budget.get("max_budget"):
        reply = optional(f"{url}/team/info?team_id={quote(team['team_id'], safe='')}", headers)
        info = reply.get("team_info") or {}
        row = mine(info.get("team_memberships") or reply.get("team_memberships"))
        if not budget.get("max_budget"):
            budget = row.get("litellm_budget_table") or info.get("team_member_budget_table") or {}
        if spend is None:
            spend = row.get("spend")
    if spend is None or not budget.get("max_budget"):
        return None
    return spent("Team member", {**budget, "spend": spend})


def spend_report(url, headers):
    """A key that may not read /key/info can often still read what it spent this month."""
    today = datetime.now(timezone.utc).date()
    span = f"start_date={today.replace(day=1)}&end_date={today}"
    who, rows = "key", optional(f"{url}/key/spend/report?{span}", headers)
    if not rows:
        who, rows = "user", request(f"{url}/user/spend/report?{span}", headers)
    if not rows:
        raise LimitError("LiteLLM sent no spend")
    return report("LiteLLM", [window("Month", money=f"{usd(sum(row['total_cost'] for row in rows))} spent by this {who}")],
                  logs="litellm")


def fetch(key):
    url, headers = address("LITELLM_URL").removesuffix("/v1"), bearer(key)
    try:
        info = request(f"{url}/key/info", headers)["info"]
    except LimitError as error:
        if error.code not in (401, 403, 404):
            raise
        return [spend_report(url, headers)]
    user_id, team_id, account = info.get("user_id"), info.get("team_id"), ""
    windows = [spent("Key", info)]
    if user_id:
        user = request(f"{url}/user/info?user_id={quote(user_id, safe='')}", headers)
        person = user["user_info"]
        account = person.get("user_email") or person.get("user_alias")
        team = next((t for t in user.get("teams") or [] if team_id and t["team_id"] == team_id), None)
        member = member_budget(url, headers, user_id, team) if team and not person.get("max_budget") else None
        windows.append(member or spent("Personal", person))
    else:
        team = request(f"{url}/team/info?team_id={quote(team_id, safe='')}", headers)["team_info"] if team_id else None
    if team:
        windows.append(spent("Team", team))
    return [report("LiteLLM", windows, account, logs="litellm")]


SOURCES = [key_source("litellm", "LiteLLM", "LITELLM_API_KEY", "A key for your LiteLLM gateway", fetch,
                      also={"LITELLM_URL": "Address"})]
