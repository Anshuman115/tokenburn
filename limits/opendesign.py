"""Open Design coding plan credits. Format from CodexBar (MIT)."""
import re

from .common import LimitError, amount, cookie, key_source, number, report, request

API = "https://amr-api.open-design.ai/api/v1/workspaces"
NAMES = {18000: "5 hours", 604800: "Week"}


def parse(workspace, usage):
    if usage["workspaceId"] != workspace["workspaceId"]:
        raise LimitError("Open Design answered for another workspace")
    windows = [amount(NAMES[item["durationSeconds"]], number(item["usedCredits"]), number(item["limitCredits"]),
                      unit="credits", resets_at=item.get("resetsAt"), duration=item["durationSeconds"])
               for item in (usage["windows"] if usage["eligible"] else []) if item["durationSeconds"] in NAMES]
    if not windows:
        raise LimitError("This Open Design workspace has no coding plan")
    windows.sort(key=lambda w: w["duration"])
    return report("Open Design", windows, workspace.get("workspaceName"),
                  usage.get("tier") or workspace.get("personalMembershipTier"))


def fetch(value):
    workspace = request(f"{API}/current", cookie(value))
    id = workspace["workspaceId"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", id):  # It becomes part of an address and a header.
        raise LimitError("Open Design sent a workspace id that is not in a known form")
    return [parse(workspace, request(f"{API}/{id}/billing/coding-plan-usage", {**cookie(value), "X-Vela-Workspace-Id": id}))]


SOURCES = [key_source("opendesign", "Open Design", "OPENDESIGN_COOKIE",
                      "The Cookie header of a request to amr-api.open-design.ai on the billing page", fetch)]
