"""Nous Portal plan, from the login of Hermes Agent. Format from CodexBar and token-monitor (MIT)."""
import os
from pathlib import Path
from time import time
from urllib.parse import urlsplit

from common import HOME, epoch, folder

from .common import LimitError, SignInAgain, Source, amount, bearer, claims, number, read_json, report, request, usd, window

PORTAL = "https://portal.nousresearch.com"
GAUGES = {"day": ("Day", 86400), "week": ("Week", 604800), "month": ("Month", None), "top_tier": ("Month, large models", None)}


def files():
    default = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData/Local") / "hermes" if os.name == "nt" else HOME / ".hermes"
    home = folder("HERMES_HOME", default)
    return [home / "auth.json", home / "shared/nous_auth.json"]


def stored(login):
    """The Nous login in one auth file, in any of the layouts Hermes has used. A guest login has no access token."""
    for state in ((login.get("providers") or {}).get("nous"), (login.get("systems") or {}).get("nous_portal")):
        if state and (state.get("access_token") or state.get("auth_method") == "anonymous"):
            return state
    pool = [entry for entry in (login.get("credential_pool") or {}).get("nous") or [] if entry.get("access_token")
            and (str(entry.get("auth_type")).lower().startswith("oauth") or entry.get("refresh_token"))]
    if pool:  # The order Hermes itself uses.
        return max(pool, key=lambda entry: (epoch(entry.get("agent_key_expires_at")) or 0,
                                            epoch(entry.get("expires_at")) or 0, -(entry.get("priority") or 0)))
    return login if login.get("access_token") else None


def current():
    """The login to use. Hermes renews it, and a second program that did so would end the session."""
    logins = [state for path in files() if path.is_file() and (state := stored(read_json(path)))]
    if not logins or logins[0].get("auth_method") == "anonymous":
        raise SignInAgain("Run hermes and sign in to Nous Portal")
    person = claims(logins[0]["access_token"]).get("sub")
    for state in logins:
        token = state.get("access_token")
        # The shared copy may be newer, but it may also be another person's.
        if token and (state is logins[0] or (person and claims(token).get("sub") == person)):
            expires = epoch(state.get("expires_at")) or claims(token).get("exp")
            if not expires or expires - 60 > time():
                return state
    raise SignInAgain("Run hermes to renew the Nous Portal login")


def portal(address):
    """The token only goes to Nous, whatever the auth file says."""
    parts = urlsplit((address or "").strip().rstrip("/"))
    trusted = parts.netloc == "nousresearch.com" or parts.netloc.endswith(".nousresearch.com")
    return f"https://{parts.netloc}" if trusted and parts.scheme == "https" and "@" not in parts.netloc else PORTAL


def fetch():
    login = current()
    return [read(request(portal(login.get("portal_base_url")) + "/api/oauth/account", bearer(login["access_token"])))]


def read(data):
    if data.get("error"):
        raise LimitError("Nous Portal reported an account error")
    plan, access = data.get("subscription") or {}, data.get("paid_service_access") or {}

    def first(*values):
        return next((number(value) for value in values if value is not None), None)

    grant, rollover = first(plan.get("monthly_credits")), first(plan.get("rollover_credits"))
    left = first(plan.get("credits_remaining"), access.get("subscription_credits_remaining"))
    windows = gauges((data.get("usage_window") or {}).get("gauges") or [])
    # A plan with gauges reports a grant of 0, and "$0.00 left" would read as used up.
    if grant or not windows:
        if left is not None:
            within = grant and left <= grant
            windows.append(amount("Subscription credits", left=max(0, left), limit=grant if within else None, unit="$",
                                  resets_at=plan.get("current_period_end") if within else None))
        elif grant:
            windows.append(window("Subscription credits", money=f"{usd(grant)} a month"))
    if rollover:
        windows.append(amount("Rollover credits", left=rollover, unit="$"))
    for name, value in (("Top-up credits", first(data.get("purchased_credits_remaining"),
                                                 access.get("purchased_credits_remaining"))),
                        ("Total usable", first(access.get("total_usable_credits")))):
        if value is not None:
            windows.append(amount(name, left=value, unit="$"))
    if not windows:
        raise LimitError("Nous Portal gave no credit amounts")
    return report("Nous Portal", windows, (data.get("user") or {}).get("email"), plan.get("plan"), "nous")


def gauges(rows):
    """used_bp is hundredths of a percent. Hermes drops an entry it does not know, and so does this."""
    known = {}
    for row in rows:
        used = row.get("used_bp")
        if row.get("id") and row.get("scope") in ("all", "top_tier") and isinstance(used, int) and 0 <= used <= 10000:
            known.setdefault(row["id"], row)
    # Hermes shows gauges only if one of them covers every model.
    if not any(row["scope"] == "all" for row in known.values()):
        return []
    windows = []
    for id, row in known.items():
        name, duration = GAUGES.get(id, (row.get("label") or id, None))
        reset = epoch(row.get("resets_at_ms") or None)
        if reset and reset > time() + 366 * 86400:  # Not a real time.
            reset = None
        windows.append(window(name, 1 - row["used_bp"] / 10000, reset, duration))
    return windows


SOURCES = [Source("nous", "Nous Portal", "Signed in with Hermes Agent", lambda: any(path.is_file() for path in files()), fetch)]
