"""Gemini CLI. Format from CodexBar and codeburn (MIT)."""
from time import time

from common import HOME

from .common import LimitError, SignInAgain, Source, bearer, claims, optional, read_json, report, request, window

ASSIST = "https://cloudcode-pa.googleapis.com/v1internal:"
LOGIN = HOME / ".gemini/oauth_creds.json"
SETTINGS = HOME / ".gemini/settings.json"
GONE = "Google no longer serves this account through Gemini CLI. Use Antigravity"


def found():
    """An API key or Vertex AI user can still have an old Google login on disk."""
    if not LOGIN.is_file():
        return False
    try:
        auth = read_json(SETTINGS).get("security", {}).get("auth", {})
    except (SignInAgain, ValueError):  # No settings file, or one with comments, which Gemini allows.
        return True
    return auth.get("selectedType") not in ("api-key", "gemini-api-key", "vertex-ai")


def project_of(assist):
    project = assist.get("cloudaicompanionProject")
    return project.get("id") or project.get("projectId") if isinstance(project, dict) else project


def fetch():
    saved = read_json(LOGIN)
    token = saved.get("access_token")
    if not token or (saved.get("expiry_date") or float("inf")) / 1000 <= time():
        raise SignInAgain("The Gemini login has expired. Open Gemini CLI to renew it")
    identity = claims(saved.get("id_token"))
    assist = optional(ASSIST + "loadCodeAssist", bearer(token), {"metadata": {"ideType": "GEMINI_CLI", "pluginType": "GEMINI"}})
    tier = (assist.get("currentTier") or {}).get("id")
    # Google closed Gemini CLI to personal accounts. Paid and Workspace accounts can carry the same mark and still work.
    closed = (any(t.get("reasonCode") == "UNSUPPORTED_CLIENT" for t in assist.get("ineligibleTiers") or [])
              and not (assist.get("paidTier") or {}).get("name") and not identity.get("hd"))
    if closed and not tier:
        raise LimitError(GONE)
    project = project_of(assist)
    try:
        quota = request(ASSIST + "retrieveUserQuota", bearer(token), {"project": project} if project else {})
    except SignInAgain as error:
        if error.code == 403 and closed and tier != "standard-tier":
            raise LimitError(GONE) from None
        raise
    return [parse(quota, assist, identity)]


def parse(quota, assist, identity):
    lowest = {}
    for bucket in quota.get("buckets") or []:  # One model can have several buckets. The lowest one stops the work.
        model, left = bucket.get("modelId"), bucket.get("remainingFraction")
        if model and left is not None and (model not in lowest or left < lowest[model][0]):
            lowest[model] = left, bucket.get("resetTime")
    if not lowest:
        raise LimitError("Gemini gave no quota for this account")
    windows = [window(f"Day, {model}", left, reset, 86400) for model, (left, reset) in sorted(lowest.items())]
    plan = (assist.get("paidTier") or {}).get("name") or {
        "standard-tier": "Paid", "legacy-tier": "Legacy", "free-tier": "Workspace" if identity.get("hd") else "Free",
    }.get((assist.get("currentTier") or {}).get("id"))
    return report("Gemini", windows, identity.get("email"), plan, "google-gemini-cli")


SOURCES = [Source("gemini", "Gemini", "Signed in with Gemini CLI", found, fetch)]
