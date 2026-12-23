"""JetBrains AI, from the quota file the IDE saves. Format from CodexBar (MIT)."""
import json
import os
import xml.etree.ElementTree as ElementTree

from common import HOME, app_support

from .common import SignInAgain, Source, amount, report, window

UNITS = 100_000  # Quota units in one top-up credit.


def quota_files():
    roots = [app_support("JetBrains"), app_support("Google")]  # Android Studio is under Google.
    if os.name != "nt":
        roots.append(HOME / ".local/share/JetBrains")
    return [f for root in roots for f in root.glob("*/options/AIAssistantQuotaManager2.xml")]


def parse(xml, ide="", fetched_at=None):
    options = {option.get("name"): option.get("value") for option in ElementTree.fromstring(xml).iterfind(
        ".//component[@name='AIAssistantQuotaManager2']/option")}
    if not options.get("quotaInfo"):
        raise SignInAgain("Open AI Assistant in a JetBrains IDE so it saves its quota")
    info = json.loads(options["quotaInfo"])
    # The totals beside tariffQuota include top-up credits. Older IDEs have only the totals.
    month = info.get("tariffQuota") or info
    used, limit = float(month["current"]), float(month["maximum"])
    refill = json.loads(options.get("nextRefill") or "{}")
    windows = [window("Month", 1 - used / limit if limit else None, refill.get("next"))]
    bought = info.get("topUpQuota") or {}
    if bought.get("available") is not None and float(bought["maximum"]):
        windows.append(amount("Top-up credits", left=float(bought["available"]) / UNITS, unit="credits"))
    return report("JetBrains AI", windows, ide, info.get("type"), fetched_at=fetched_at)


def fetch():
    files = quota_files()
    if not files:
        raise SignInAgain("Open AI Assistant in a JetBrains IDE so it saves its quota")
    latest = max(files, key=lambda f: f.stat().st_mtime)
    return [parse(latest.read_text(), latest.parent.parent.name, latest.stat().st_mtime)]


SOURCES = [Source("jetbrains", "JetBrains AI", "AI Assistant in a JetBrains IDE on this computer",
                  lambda: bool(quota_files()), fetch)]
