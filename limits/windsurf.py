"""Windsurf, from the plan the editor saves. Format from CodexBar (MIT)."""
import json

from .common import LimitError, SignInAgain, Source, amount, report, window
from .vscode import state_file, state_value


def parse(plan, fetched_at=None):
    """Newer plans have a daily and a weekly percentage, older ones two counts."""
    quota, counts = plan.get("quotaUsage") or {}, plan.get("usage") or {}
    windows = []
    for kind, name, duration in (("daily", "Day", 86400), ("weekly", "Week", 7 * 86400)):
        if (left := quota.get(f"{kind}RemainingPercent")) is not None:
            windows.append(window(name, left / 100, quota.get(f"{kind}ResetAtUnix"), duration))
    if not windows:
        for name, limit, used, left in (("Messages", "messages", "usedMessages", "remainingMessages"),
                                        ("Flow actions", "flowActions", "usedFlowActions", "remainingFlowActions")):
            if counts.get(limit) and (used in counts or left in counts):
                windows.append(amount(name, counts.get(used), counts[limit], counts.get(left), name.lower()))
    if not windows:
        raise LimitError("Windsurf has not saved any limits. Open Windsurf to renew them")
    return report("Windsurf", windows, plan=plan.get("planName"), fetched_at=fetched_at)


def fetch():
    saved = state_value("Windsurf", "windsurf.settings.cachedPlanInfo")
    if not saved:
        raise SignInAgain("Open Windsurf and sign in")
    return [parse(json.loads(saved), state_file("Windsurf").stat().st_mtime)]


SOURCES = [Source("windsurf", "Windsurf", "Signed in to the Windsurf editor", lambda: state_file("Windsurf").is_file(), fetch)]
