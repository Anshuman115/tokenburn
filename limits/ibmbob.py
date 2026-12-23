"""IBM Bob's Bobcoins. Format from CodexBar (MIT)."""
from urllib.parse import quote, urlsplit

from .common import LimitError, amount, bearer, claims, key_source, report, request

BASE = "https://api.us-east.bob.ibm.com"


def authorization(key):
    return bearer(key) if claims(key) else {"Authorization": f"Apikey {key}"}


def regional(domain):
    """The profile names the host of a region. The key only goes to IBM Bob's own hosts."""
    if not domain:
        return BASE
    host = f"api.{domain.lower().removeprefix('api.')}"
    if urlsplit(f"https://{host}").netloc != host or not host.endswith(".bob.ibm.com"):
        raise LimitError("IBM Bob named a host that is not its own")
    return f"https://{host}"


def parse(seats):
    """seats is a list of (instance, team, this member's budget in the team)."""
    if not seats:
        raise LimitError("IBM Bob returned no subscription or team for this key")
    windows = []
    for instance, team, budget in seats:
        limit = budget.get("budget_limit")
        if limit is None:
            limit = team.get("budget_limit")
        if limit is not None and limit < 0:  # Unlimited.
            limit = None
        names = [instance.get("instance_name") or instance.get("name") or instance["instance_id"], team.get("name") or team["id"]]
        windows.append(amount(", ".join(["Month", *dict.fromkeys(names)]), max(0, budget["usage"]), limit, unit="Bobcoins",
                              resets_at=instance.get("refresh_at")))
    return report("IBM Bob", windows, plan=seats[0][0].get("plan_name"))


def fetch(key):
    headers = authorization(key)
    seats = []
    for instance in request(f"{BASE}/admin/v1/profile", headers)["instances"]:
        if not (user := instance.get("user_id")):
            continue
        for team in instance["teams"]:
            url = (f"{regional(instance.get('region_domain'))}/admin/v1/teams/{quote(team['id'], safe='')}"
                   f"/users/{quote(user, safe='')}")
            seats.append((instance, team, request(
                url, {**headers, "x-instance-id": instance["instance_id"], "x-team-id": team["id"]})))
    return [parse(seats)]


SOURCES = [key_source("ibmbob", "IBM Bob", "BOBSHELL_API_KEY", "An API key from bob.ibm.com", fetch)]
