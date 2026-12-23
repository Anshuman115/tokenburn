"""Print the last day's burn and every account's limits as JSON, for the menu bar app and for scripts."""
import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

import limits
from collect import count_requests, log_files, parse, parse_changed, sessions_of
from common import DATA, config, provider_name, save_config

HOUR = 3600
RECENT = DATA / "recent.pickle"


def recent_logs(since):
    """Only logs written since then can hold requests from it. A forked thread also needs the logs it copied."""
    logs = list(log_files([]))
    recent = [j for j in logs if j[2][1] / 1e9 >= since]
    files = sessions_of(parse_changed(recent, RECENT, keep=False))
    threads = {(cli, parsed["thread"]) for cli, _, parsed in files}
    for cli, _, parsed in files:  # Grows while it runs, to reach the parents of parents.
        parent = parsed["parent"]
        if parent and (cli, parent) not in threads:
            threads.add((cli, parent))
            found = [j for j in logs if j[0] == cli and parent in j[1]]
            files += [(cli, path, s) for (cli, path, _), sessions, _ in map(parse, found) for s in sessions or []]
    return files


def burn(now):
    since = now - 24 * HOUR
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    hours, today, last_hour, accounts = [0] * 24, [0, 0], [0, 0], defaultdict(dict)
    repos, models = Counter(), Counter()
    for when, _, provider, account, model, repo, _, tokens, cost in count_requests(recent_logs(since), since)[0]:
        amount = sum(cost), sum(tokens)
        hours[min(int((when - since) // HOUR), 23)] += amount[0]
        for total, start in ((today, midnight), (last_hour, now - HOUR)):
            if when >= start:
                total[0] += amount[0]
                total[1] += amount[1]
        if when >= midnight:
            accounts[provider][account] = accounts[provider].get(account, 0) + amount[0]
            repos[repo] += amount[0]
            models[model] += amount[0]
    top = [[{"name": name, "cost": cost} for name, cost in total.most_common(3) if cost] for total in (repos, models)]
    return {"todayCost": today[0], "todayTokens": today[1], "hourCost": last_hour[0], "hourTokens": last_hour[1],
            "hours": hours, "repos": top[0], "models": top[1]}, accounts


def add_costs(reports, burned):
    """Put today's cost beside each limit. Returns today's cost of every provider, highest first."""
    names = {r["logs"]: r["provider"] for r in reports}
    for r in reports:
        costs = burned.get(r["logs"], {})
        alone = sum(other["logs"] == r["logs"] for other in reports) == 1
        # Logs do not always name the account, which is no problem if there is only one.
        r["todayCost"] = None if r["logs"] is None else sum(
            cost for account, cost in costs.items() if account == r["account"] or (alone and "@" not in account))
        r["logs"] = r["logs"] and provider_name(r["logs"])  # The name the dashboard uses.
    providers = Counter()
    for id, costs in burned.items():
        providers[names.get(id) or provider_name(id)] += sum(costs.values())
    return [{"name": name, "cost": cost} for name, cost in providers.most_common()]


def status(force=False):
    now = time.time()
    out, burned = burn(now)
    reports, problems = limits.read(now, force)
    providers = add_costs(reports, burned)
    return {**out, "generated": now, "providers": providers, "accounts": reports, "problems": problems}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="ask the providers now, even if the last answer is fresh")
    parser.add_argument("--sources", action="store_true", help="list the subscriptions that can be checked")
    parser.add_argument("--on", metavar="ID", help="start checking a subscription")
    parser.add_argument("--off", metavar="ID", help="stop checking a subscription")
    parser.add_argument("--set", metavar="NAME", help="save a setting, such as an API key. The value is read from standard input")
    args = parser.parse_args()
    if args.set:
        value, text = config(), sys.stdin.readline().strip()
        value["settings"] = {k: v for k, v in {**value.get("settings", {}), args.set: text}.items() if v}
        save_config(value)
    if args.on:
        limits.turn(args.on, True)
    if args.off:
        limits.turn(args.off, False)
    if args.sources:
        print(json.dumps(limits.listing()))
    elif not (args.set or args.on or args.off):
        os.nice(10)
        print(json.dumps(status(args.refresh)))
