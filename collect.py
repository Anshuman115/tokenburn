"""Turn the session logs of every coding agent on this machine into one small usage cube (usage.json).

Reads logs only. Never reads credential secrets: from omp's agent.db it selects ids and identities.
"""
import glob
import hashlib
import json
import os
import pickle
import re
import time
from collections import Counter, defaultdict
from functools import cache
from multiprocessing import Pool
from pathlib import Path

import prices
from common import DATA, HOME, database, folder, provider_name, save
from readers import READERS, omp

CACHE = DATA / "files.pickle"
LOGINS = DATA / "claude-logins.json"
CACHE_VERSION = 8  # Raise this when a reader changes, so that old logs are read again.
BUCKET = 900 if time.localtime().tm_gmtoff % 1800 else 1800  # Seconds. Must line up with local midnight.
UNKNOWN = "unknown account"
DIMS = ("cli", "provider", "account", "model", "repo", "session")


# ---------- reading logs ----------


def parse(job):
    """Returns the job, its sessions and the error if this log is not in a form its reader knows."""
    cli, path, _ = job
    try:
        return job, READERS[cli].parse(path), None
    except FileNotFoundError:
        return job, [], None
    except Exception as error:  # One tool's new log format must not hide the usage of all the others.
        return job, None, f"{type(error).__name__}: {error}"


def log_files(problems):
    """Yields (cli, path, stamp) for every log. A tool whose folders cannot be listed is added to problems."""
    for cli, reader in READERS.items():
        try:
            paths = {path for pattern in reader.files() for path in glob.iglob(pattern, recursive=True)}
        except Exception as error:  # Some tools keep the list of their folders in a file that may be damaged.
            problems.append((cli, "", f"{type(error).__name__}: {error}"))
            continue
        for path in paths:
            size = changed = 0
            for part in (path, *map(str, reader.beside(path))):
                for file in (part, part + "-wal"):  # SQLite keeps recent changes in the second one.
                    try:
                        st = os.stat(file)
                    except (FileNotFoundError, NotADirectoryError):
                        continue
                    if st.st_size:
                        size, changed = size + st.st_size, max(changed, st.st_mtime_ns)
            yield cli, path, (size, changed)


def parse_changed(jobs, cache, keep):
    """Returns {(cli, path): (stamp, sessions, error)}. Parses only the logs that changed since the cache was written.

    keep says whether logs that are not among the jobs stay in the cache.
    """
    known = {}
    if cache.exists():
        version, known = pickle.loads(cache.read_bytes())
        if version != CACHE_VERSION:
            known = {}
    if not keep:
        known = {j[:2]: known[j[:2]] for j in jobs if j[:2] in known}
    stale = [j for j in jobs if known.get(j[:2], (None,))[0] != j[2]]
    if len(stale) > 20:
        with Pool() as pool:
            fresh = pool.map(parse, sorted(stale, key=lambda j: -j[2][0]), chunksize=4)
    else:
        fresh = map(parse, stale)
    for (*key, stamp), sessions, error in fresh:
        old = known.get(tuple(key), (None, [], None))[1]
        known[tuple(key)] = (stamp, old if sessions is None else sessions, error)
    if stale:
        save(cache, pickle.dumps((CACHE_VERSION, known)))
    return known


def sessions_of(known):
    return [(cli, path, s) for (cli, path), (_, sessions, _) in known.items() for s in sessions]


def parse_all():
    """Every session. Files the tools have deleted stay in the cache, so history stays."""
    problems = []
    known = parse_changed(list(log_files(problems)), CACHE, keep=True)
    problems += [(cli, path, error) for (cli, path), (_, _, error) in known.items() if error]
    return sessions_of(known), problems


# ---------- who paid ----------


class Accounts:
    """Resolve credential ids and pin hashes to emails, using identities omp has recorded in one profile."""

    def __init__(self, home, omp_files):
        self.by_hash, self.by_uuid, self.by_id, self.first_seen = {}, {}, {}, defaultdict(dict)
        if (home / "agent.db").exists():
            self.read_identities(home / "agent.db")
        # Ids change on every login. An old id belongs to the account whose pin it appears under most often.
        votes = defaultdict(Counter)
        for parsed in omp_files:
            for row in parsed["rows"]:
                pin = self.pinned(parsed["pins"], row[3], row[1])
                if row[5] is not None and pin in self.by_hash:
                    votes[(row[3], row[5])][self.by_hash[pin]] += 1
        for key, count in votes.items():
            self.by_id.setdefault(key, count.most_common(1)[0][0])

    def read_identities(self, path):
        db = database(path)
        for provider, key, email, first in db.execute(
                "select provider, account_key, email, min(recorded_at) from usage_history group by 1, 2, 3"):
            ids = dict(p.split(":", 1) for p in key.split("|") if ":" in p)
            if "account" not in ids or not email:
                continue
            self.by_uuid[ids["account"]] = email
            self.first_seen[provider].setdefault(email, first / 1000)
            for org in (ids.get("org", ""), ""):
                digest = hashlib.sha256("\0".join((provider, ids["account"], email, org, "")).encode()).hexdigest()
                self.by_hash[digest] = email
        self.by_id = {
            (provider, cid): identity.split("|")[0].removeprefix("email:")
            for cid, provider, identity in db.execute(
                "select id, provider, identity_key from auth_credentials where identity_key like 'email:%'")}
        db.close()

    @staticmethod
    def pinned(pins, provider, pos):
        """Pins are written after the first turn on an account, so early turns take the first pin."""
        own = pins.get(provider)
        if not own:
            return None
        return next((h for p, h in reversed(own) if p <= pos), own[0][1])

    def omp(self, row, chain):
        _, pos, when, provider, _, cid, *_ = row
        if (provider, cid) in self.by_id:
            return self.by_id[(provider, cid)]
        if provider not in self.first_seen:
            return "API key"
        pin = self.pinned(chain[0], provider, pos)
        if pin is None:
            above = {h for pins in chain[1:] for _, h in pins.get(provider, [])}
            pin = above.pop() if len(above) == 1 else None
        if pin in self.by_hash:
            return self.by_hash[pin]
        known = [e for e, first in self.first_seen[provider].items() if first <= when + 86400]
        return known[0] if len(known) == 1 else UNKNOWN


def claude_logins(now):
    """[[since, email]], oldest first. Claude Code's logs do not name the account, so note each change of login as it is seen."""
    try:
        seen = json.loads(LOGINS.read_text())
    except FileNotFoundError:
        seen = []
    try:
        email = json.loads((folder("CLAUDE_CONFIG_DIR", "~") / ".claude.json").read_text())["oauthAccount"]["emailAddress"]
    except (OSError, KeyError, ValueError):  # Signed out, or used with an API key.
        return seen or [[now, UNKNOWN]]
    if not seen or seen[-1][1] != email:
        seen.append([now, email])
        save(LOGINS, json.dumps(seen))
    return seen


def login_at(logins, when):
    """The login in use then. Use from before the first note goes to the first one."""
    return next((email for since, email in reversed(logins) if since <= when), logins[0][1])


# ---------- naming ----------


@cache
def repo_name(cwd):
    """The repo a folder is in. A worktree counts as its main repo, even after the worktree is deleted."""
    if not cwd:
        return "unknown"
    place = Path(cwd)
    for parent in (place, *place.parents) if place.is_absolute() else ():
        git = parent / ".git"
        if git.is_dir():
            return parent.name
        if git.is_file():
            main = re.match(r"gitdir: (.+?)(?:[\\/]\.git)?[\\/]worktrees[\\/]", git.read_text())
            return (parent / main[1]).resolve().name if main else parent.name
    return "~" if place == HOME else os.path.basename(cwd.rstrip("/")) or cwd


def omp_root(path, logs):
    """Subagent logs live in a folder named after the parent session: walk up to the session the user opened."""
    chain, cwd = [logs[path]["pins"]], logs[path]["cwd"]
    while (parent := os.path.dirname(path) + ".jsonl") in logs:
        path = parent
        chain.append(logs[path]["pins"])
        cwd = cwd or logs[path]["cwd"]
    return path, chain, cwd


@cache
def omp_home(path):
    return Path(re.split(r"[\\/]sessions[\\/]", path, maxsplit=1)[0])


def count_requests(files, since=0):
    """Count each request once. Returns ([when, cli, provider, account, model, repo, session, tokens, cost], names)."""
    omp_logs = {path: parsed for cli, path, parsed in files if cli == "omp"}
    by_home = {home: [] for home in omp.homes()}
    for path, parsed in omp_logs.items():
        by_home.setdefault(omp_home(path), []).append(parsed)
    accounts, logins = {home: Accounts(home, logs) for home, logs in by_home.items()}, claude_logins(time.time())
    codex_accounts = {uuid: email for known in accounts.values() for uuid, email in known.by_uuid.items()}
    models = prices.load()

    # Log names start with the session's start time, so the session that made a request comes before its forks.
    files.sort(key=lambda f: (os.path.basename(omp_root(f[1], omp_logs)[0] if f[0] == "omp" else f[1]), f[1]))
    parents = {(cli, parsed["thread"]): parsed["parent"] for cli, _, parsed in files if parsed["thread"]}
    names = {}
    unique = {}  # Forked sessions copy history: count each request once.
    for cli, path, parsed in files:
        if cli == "omp":
            session, chain, cwd = omp_root(path, omp_logs)
            head = omp_logs[session]
        else:
            session, cwd, head = parsed["id"] or path, parsed["cwd"], parsed
        family, seen = parsed["thread"], set()
        while parents.get((cli, family)) and family not in seen:  # A damaged log could name a circle of parents.
            seen.add(family)
            family = parents[cli, family]
        if not parsed["rows"]:
            continue
        repo = repo_name(cwd)
        if head["title"] or session not in names:
            names[session] = head["title"] or head["prompt"] or "Untitled"
        for row in parsed["rows"]:
            key, _, when, provider, model, account, tokens, cost, hour_writes, speed = row
            if cli == "omp":
                account = accounts[omp_home(path)].omp(row, chain)
            elif cli == "Codex":
                account = codex_accounts.get(parsed["account"], UNKNOWN)
            elif cli == "Claude Code":
                account = login_at(logins, when)
            else:
                account = account or parsed["account"] or f"{cli} login"
            old = unique.setdefault((cli, family, key), [when, cli, provider, account, model, repo, session, tokens, cost,
                                                 hour_writes, speed])
            if old[7] is tokens:
                continue
            if cli == "omp":  # Copies can differ: some carry the cost or the account and others do not.
                if old[3] == UNKNOWN:
                    old[3] = account
                old[8] = max(old[8], cost, key=sum)
            elif tokens[1] > old[7][1]:  # Claude Code logs partial counts first.
                old[7:10] = tokens, cost, hour_writes

    requests = []
    for when, cli, provider, account, model, repo, session, tokens, cost, hour_writes, speed in unique.values():
        if when < since:
            continue
        short = model.rsplit("/", 1)[-1]
        rates = prices.find(models, provider, model)
        # omp logs $0 while it has no price for a new model, and misses the long-prompt rate on some.
        doubtful = cli == "omp" and (not any(cost) or tokens[0] + tokens[2] + tokens[3] > rates.get("long_over", float("inf")))
        if cost is None or doubtful:
            estimate = [c * speed for c in prices.cost(rates, tokens, hour_writes)]
            cost = max(cost or estimate, estimate, key=sum)
        requests.append((when, cli, provider, account, short, repo, session, tokens, cost))
    return requests, names


def collect():
    started = time.time()
    files, problems = parse_all()
    requests, names = count_requests(files)

    cube = defaultdict(lambda: [0] * 9)
    for when, cli, provider, *key, tokens, cost in requests:
        cell = cube[(int(when // BUCKET), cli, provider_name(provider), *key)]
        cell[0] += 1
        for i in range(4):
            cell[1 + i] += tokens[i]
            cell[5 + i] += cost[i]

    index = [{} for _ in DIMS]
    rows = []
    for key, cell in sorted(cube.items()):
        ids = [index[i].setdefault(v, len(index[i])) for i, v in enumerate(key[1:])]
        rows.append([key[0], *ids, *cell[:5], *(round(c, 5) for c in cell[5:])])
    dims = {d: list(index[i]) for i, d in enumerate(DIMS)}
    out = {"generated": int(time.time() * 1000), "bucketMs": BUCKET * 1000, "dims": dims,
           "titles": [names[s] for s in dims["session"]], "rows": rows,
           "problems": Counter(cli for cli, _, _ in problems)}
    save(DATA / "usage.json", json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    for cli, path, error in problems:
        print(f"Could not read {cli} log {path}: {error}")
    print(f"{len(requests):,} requests from {len(files):,} sessions -> {len(rows):,} rows in {time.time() - started:.1f}s",
          flush=True)


if __name__ == "__main__":
    collect()
