"""Print the last day's burn and every account's limits as JSON, for the menu bar app."""
import json
import os
import shutil
import subprocess
import time
from collections import defaultdict
from datetime import datetime

from collect import HOME, PARSERS, count_requests, log_files

HOUR = 3600
NAMES = {"anthropic": "Claude", "openai-codex": "Codex", "litellm": "LiteLLM"}
WINDOWS = {"5h": "5 hours", "7d": "Week", "30d": "Month"}


def recent_logs(since):
    """Only logs written since then can hold requests from it. A forked Codex thread also needs the logs it copied."""
    logs = list(log_files())
    files = [(cli, path, PARSERS[cli](path)) for cli, path, stamp in logs if stamp[1] / 1e9 >= since]
    threads = {parsed["thread"] for cli, _, parsed in files if cli == "Codex"}
    for cli, _, parsed in files:  # Grows while it runs, to reach the parents of parents.
        parent = parsed.get("parent") if cli == "Codex" else None
        if parent and parent not in threads:
            threads.add(parent)
            files += [("Codex", path, PARSERS["Codex"](path)) for cli, path, _ in logs if cli == "Codex" and parent in path]
    return files


def burn(now):
    since = now - 24 * HOUR
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    hours, today, last_hour, accounts = [0] * 24, [0, 0], [0, 0], defaultdict(float)
    for when, _, provider, account, *_, tokens, cost in count_requests(recent_logs(since), since)[0]:
        amount = sum(cost), sum(tokens)
        hours[min(int((when - since) // HOUR), 23)] += amount[0]
        for total, start in ((today, midnight), (last_hour, now - HOUR)):
            if when >= start:
                total[0] += amount[0]
                total[1] += amount[1]
        if when >= midnight:
            accounts[(provider, account)] += amount[0]
    return {"todayCost": today[0], "todayTokens": today[1], "hourCost": last_hour[0], "hourTokens": last_hour[1],
            "hours": hours}, accounts


def seconds(value):
    """omp gives reset times in milliseconds and expiry times as ISO text."""
    if isinstance(value, str):
        return datetime.fromisoformat(value).timestamp()
    return value / 1000 if value else None


def window(limit):
    span, amount = limit.get("window") or {}, limit["amount"]
    name = WINDOWS.get(span.get("id"), limit["label"])
    if amount.get("unit") != "percent":
        name = limit["label"]
    elif tier := limit["scope"].get("tier"):
        name = f"{name}, {tier.capitalize()}"
    out = {"name": name, "left": max(0, min(1, amount.get("remainingFraction", 1 - amount.get("usedFraction", 0)))),
           "resetsAt": seconds(span.get("resetsAt")), "duration": (span.get("durationMs") or 0) / 1000 or None}
    if amount.get("unit") == "usd":
        out["money"] = f"${amount['used']:,.0f} of ${amount['limit']:,.0f}"
    return out


def limits(accounts):
    omp = shutil.which("omp") or str(HOME / ".local/bin/omp")
    reply = subprocess.run([omp, "usage", "--json"], capture_output=True, text=True, timeout=60, cwd=HOME)
    if reply.returncode:
        raise RuntimeError(reply.stderr.strip().splitlines()[-1] if reply.stderr.strip() else "omp usage failed")
    out = []
    for report in json.loads(reply.stdout)["reports"]:
        meta, provider = report.get("metadata") or {}, report["provider"]
        # A limit of 0 is a feature the plan does not have, such as Codex credits.
        windows = [window(x) for x in report["limits"] if x["amount"].get("limit") != 0]
        if "5h" in meta.get("inactiveSharedGates", []):
            windows.insert(0, {"name": WINDOWS["5h"], "left": 1, "resetsAt": None, "duration": None})
        resets = [{"expiresAt": seconds(c.get("expiresAt"))} for c in (report.get("resetCredits") or {}).get("credits", [])
                  if c.get("status") == "available" and c.get("usable", True)]
        out.append({"provider": NAMES.get(provider, provider), "account": meta.get("email") or "",
                    "todayCost": accounts.get((provider, meta.get("email") or f"{provider} key"), 0),
                    "plan": (meta.get("subscriptionPlan") or meta.get("planType") or "").capitalize(),
                    "fetchedAt": seconds(report.get("fetchedAt")), "windows": windows,
                    "resets": sorted(resets, key=lambda r: r["expiresAt"] or float("inf"))})
    order = list(NAMES.values())
    out.sort(key=lambda a: (order.index(a["provider"]) if a["provider"] in order else len(order), a["account"]))
    return out


def status():
    now = time.time()
    out, accounts = burn(now)
    out["generated"] = now
    try:
        out["accounts"], out["limitsError"] = limits(accounts), None
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        out["accounts"], out["limitsError"] = [], str(error) or type(error).__name__
    return out


if __name__ == "__main__":
    os.nice(10)
    print(json.dumps(status()))
