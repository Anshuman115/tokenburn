"""Turn the session logs of every coding agent on this machine into one small usage cube (data/usage.json).

Reads logs only. Never reads credential secrets: from omp's agent.db it selects ids and identities.
"""
import glob
import hashlib
import json
import os
import pickle
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import prices
from common import DATA, HOME, folder
from readers import READERS, omp

CACHE = DATA / "files.pickle"
CACHE_VERSION = 5  # Raise this when a reader changes, so that old logs are read again.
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


def log_files():
    for cli, reader in READERS.items():
        for path in {path for pattern in reader.files() for path in glob.iglob(pattern, recursive=True)}:
            try:
                st = os.stat(path)
                stamp = st.st_size, st.st_mtime_ns
                if os.path.exists(path + "-wal"):  # SQLite keeps recent changes in this file.
                    wal = os.stat(path + "-wal")
                    stamp = st.st_size + wal.st_size, max(st.st_mtime_ns, wal.st_mtime_ns)
            except FileNotFoundError:  # Moved to an archive while listing.
                continue
            yield cli, path, stamp


def parse_all():
    """Parse only files that changed since the last run. Files the tools have deleted stay in the cache, so history stays."""
    cache = {}
    if CACHE.exists():
        version, cache = pickle.loads(CACHE.read_bytes())
        if version != CACHE_VERSION:
            cache = {}
    stale = [j for j in log_files() if cache.get(j[:2], (None,))[0] != j[2]]
    if len(stale) > 20:
        with Pool() as pool:
            fresh = pool.map(parse, sorted(stale, key=lambda j: -j[2][0]), chunksize=4)
    else:
        fresh = map(parse, stale)
    for (*key, stamp), sessions, error in fresh:
        old = cache.get(tuple(key), (None, [], None))[1]
        cache[tuple(key)] = (stamp, old if sessions is None else sessions, error)
    if stale:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps((CACHE_VERSION, cache)))
        tmp.replace(CACHE)
    problems = [(cli, path, error) for (cli, path), (_, _, error) in cache.items() if error]
    return [(cli, path, s) for (cli, path), (_, sessions, _) in cache.items() for s in sessions], problems


# ---------- who paid ----------


class Accounts:
    """Resolve credential ids and pin hashes to emails, using identities omp has recorded."""

    def __init__(self, omp_files):
        self.by_hash, self.by_uuid, self.by_id, self.first_seen = {}, {}, {}, defaultdict(dict)
        if (omp.root() / "agent.db").exists():
            self.read_identities()
        # Ids change on every login. An old id belongs to the account whose pin it appears under most often.
        votes = defaultdict(Counter)
        for parsed in omp_files:
            for row in parsed["rows"]:
                pin = self.pinned(parsed["pins"], row[3], row[1])
                if row[5] is not None and pin in self.by_hash:
                    votes[(row[3], row[5])][self.by_hash[pin]] += 1
        for key, count in votes.items():
            self.by_id.setdefault(key, count.most_common(1)[0][0])

    def read_identities(self):
        db = sqlite3.connect(f"file:{omp.root()}/agent.db?mode=ro", uri=True)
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
            return f"{provider} key"
        pin = self.pinned(chain[0], provider, pos)
        if pin is None:
            above = {h for pins in chain[1:] for _, h in pins.get(provider, [])}
            pin = above.pop() if len(above) == 1 else None
        if pin in self.by_hash:
            return self.by_hash[pin]
        known = [e for e, first in self.first_seen[provider].items() if first <= when + 86400]
        return known[0] if len(known) == 1 else UNKNOWN


def claude_login():
    try:
        return json.loads((folder("CLAUDE_CONFIG_DIR", "~") / ".claude.json").read_text())["oauthAccount"]["emailAddress"]
    except (OSError, KeyError, ValueError):
        return UNKNOWN


# ---------- naming ----------


def repo_name(cwd, seen={}):
    if not cwd:
        return "unknown"
    if cwd not in seen:
        name = None
        if os.path.isdir(cwd):
            r = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                               capture_output=True, text=True)
            if r.returncode == 0:
                name = os.path.basename(os.path.dirname(r.stdout.strip()))
        seen[cwd] = name or ("~" if cwd == str(HOME) else os.path.basename(cwd.rstrip("/"))) or cwd
    return seen[cwd]


def omp_root(path, logs):
    """Subagent logs live in a folder named after the parent session: walk up to the session the user opened."""
    chain, cwd = [logs[path]["pins"]], logs[path]["cwd"]
    while (parent := os.path.dirname(path) + ".jsonl") in logs:
        path = parent
        chain.append(logs[path]["pins"])
        cwd = cwd or logs[path]["cwd"]
    return path, chain, cwd


def count_requests(files, since=0):
    """Count each request once. Returns ([when, cli, provider, account, model, repo, session, tokens, cost], names)."""
    omp_logs = {path: parsed for cli, path, parsed in files if cli == "omp"}
    accounts, login = Accounts(omp_logs.values()), claude_login()
    models = prices.load()

    # Log names start with the session's start time, so the session that made a request comes before its forks.
    files.sort(key=lambda f: (os.path.basename(omp_root(f[1], omp_logs)[0] if f[0] == "omp" else f[1]), f[1]))
    parents = {parsed["thread"]: parsed["parent"] for cli, _, parsed in files if cli == "Codex"}
    names = {}
    unique = {}  # Forked sessions copy history: count each request once.
    for cli, path, parsed in files:
        if cli == "omp":
            session, chain, cwd = omp_root(path, omp_logs)
            head = omp_logs[session]
        else:
            session, cwd, head = parsed["id"] or path, parsed["cwd"], parsed
        if cli == "Codex":  # Equal counts are the same request only within one family of threads.
            family = parsed["thread"]
            while parents.get(family):
                family = parents[family]
        if not parsed["rows"]:
            continue
        repo = repo_name(cwd)
        if head["title"] or session not in names:
            names[session] = head["title"] or head["prompt"] or "Untitled"
        for row in parsed["rows"]:
            key, _, when, provider, model, account, tokens, cost, hour_writes, speed = row
            if cli == "omp":
                account = accounts.omp(row, chain)
            elif cli == "Codex":
                key, account = (family, key), accounts.by_uuid.get(parsed["account"], UNKNOWN)
            elif cli == "Claude Code":
                account = login
            else:
                account = account or parsed["account"] or f"{cli} login"
            old = unique.setdefault((cli, key), [when, cli, provider, account, model, repo, session, tokens, cost,
                                                 hour_writes, speed])
            if old[7] is tokens:
                continue
            if cli == "omp":  # Copies can differ: some carry the cost or the account and others do not.
                if old[3] == UNKNOWN:
                    old[3] = account
                old[8] = max(old[8], cost, key=sum)
            elif tokens[1] > old[7][1]:  # Claude Code logs partial counts first.
                old[7], old[9] = tokens, hour_writes

    requests = []
    for when, cli, provider, account, model, repo, session, tokens, cost, hour_writes, speed in unique.values():
        if when < since:
            continue
        short = model.rsplit("/", 1)[-1]
        rates = prices.find(models, provider, model)
        # omp logs $0 while it has no price for a new model, and misses the long-prompt rate on some.
        if not cost or not any(cost) or tokens[0] + tokens[2] + tokens[3] > rates.get("long_over", float("inf")):
            estimate = [c * speed for c in prices.cost(rates, tokens, hour_writes)]
            cost = max(cost, estimate, key=sum) if cost else estimate
        requests.append((when, cli, provider, account, short, repo, session, tokens, cost))
    return requests, names


def collect():
    started = time.time()
    DATA.mkdir(exist_ok=True)
    files, problems = parse_all()
    requests, names = count_requests(files)

    cube = defaultdict(lambda: [0] * 9)
    for when, *key, tokens, cost in requests:
        cell = cube[(int(when // BUCKET), *key)]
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
    tmp = DATA / "usage.tmp"
    tmp.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(DATA / "usage.json")
    for cli, path, error in problems:
        print(f"Could not read {cli} log {path}: {error}")
    print(f"{len(requests):,} requests from {len(files):,} sessions -> {len(rows):,} rows in {time.time() - started:.1f}s",
          flush=True)


if __name__ == "__main__":
    collect()
