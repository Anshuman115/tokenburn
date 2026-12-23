"""Turn omp, Claude Code and Codex session logs into one small usage cube (data/usage.json).

Reads logs only. Never reads credential secrets: from omp's agent.db it selects ids and identities.
"""
import glob
import hashlib
import json
import os
import pickle
import re
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from compression import zstd
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
CACHE = DATA / "files.pickle"
CACHE_VERSION = 4
HOME = Path.home()
OMP = HOME / ".omp/agent"
BUCKET = 1800  # Half an hour: the largest bucket that lines up with local midnight in IST.
UNKNOWN = "unknown account"
DIMS = ("cli", "provider", "account", "model", "repo", "session")


def epoch(ts):
    return datetime.fromisoformat(ts).timestamp()


def clean(text, limit=90):
    """Drop icon-font glyphs and emoji prefixes, collapse whitespace."""
    text = re.sub(r"[\ue000-\uf8ff\U000f0000-\U0010ffff\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text


def prompt_text(content):
    """First real user sentence, skipping injected blocks such as <system-reminder> and AGENTS.md."""
    parts = [content] if isinstance(content, str) else [c.get("text", "") for c in content or [] if isinstance(c, dict)]
    for part in parts:
        part = part.strip()
        if part and part[0] not in "<#":
            return clean(part)
    return ""


# ---------- one parser per CLI: each returns {cwd, title, prompt, session, pins, account, rows} ----------
# row = (dedupe key, position, epoch, provider, model, credential id, tokens[in, out, read, write], cost[4] or None,
#        1h writes, price multiple)


def parse_omp(path):
    out = {"cwd": None, "title": "", "prompt": "", "pins": defaultdict(list), "rows": []}
    models, compactions = {}, []
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            head = line[:40]
            request = head.startswith((b'{"type":"message"', b'{"type":"model_usage"'))
            if request:
                user = not out["prompt"] and b'"role":"user"' in line
                if not user and b'"usage":{' not in line:
                    continue
            elif head.startswith(b'{"type":"compaction"'):
                if b'"openaiRemoteCompaction"' not in line:
                    continue
            elif not head.startswith((b'{"type":"session"', b'{"type":"title', b'{"type":"credential_pin"')):
                continue
            try:
                d = json.loads(line)
            except ValueError:  # A line still being written by a live session.
                continue
            if d["type"] == "session":
                out["cwd"] = d.get("cwd")
                out["title"] = out["title"] or clean(d.get("title"))
            elif d["type"] == "credential_pin":
                out["pins"][d["provider"]].append((pos, d["hash"]))
            elif d["type"] == "compaction":
                remote = (d.get("preserveData") or {}).get("openaiRemoteCompaction") or {}
                if u := remote.get("usage"):
                    provider, read = remote.get("provider") or "openai-codex", u.get("cachedInputTokens", 0)
                    compactions.append((
                        (d["id"], d["timestamp"]), pos, epoch(d["timestamp"]), provider, models.get(provider, "unknown"),
                        None, [u["inputTokens"] - read, u["outputTokens"], read, 0], [0, 0, 0, 0], 0, 1))
            elif not request:
                out["title"] = clean(d.get("title")) or out["title"]
            else:
                m = d.get("message", d)
                if m.get("role") == "user":
                    out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                    continue
                u = m.get("usage")
                if not u or (d["type"] == "message" and m.get("role") != "assistant"):
                    continue
                c = u.get("cost") or {}
                models[m.get("provider")] = m.get("model") or "unknown"
                out["rows"].append((
                    (d["id"], d["timestamp"]), pos, epoch(d["timestamp"]), m.get("provider") or "unknown",
                    m.get("model") or "unknown", m.get("credentialId"),
                    [u.get(k, 0) for k in ("input", "output", "cacheRead", "cacheWrite")],
                    [c.get(k, 0) or 0 for k in ("input", "output", "cacheRead", "cacheWrite")],
                    (u.get("cttl") or {}).get("ephemeral1h") or 0, 1))
    # Older omp versions log the cost of shortening a thread only inside the compaction entry.
    counted = {(sum(r[6]) - r[6][1], r[6][1]) for r in out["rows"]}
    out["rows"] += [c for c in compactions if (sum(c[6]) - c[6][1], c[6][1]) not in counted]
    out["pins"] = dict(out["pins"])
    return out


def parse_claude(path):
    out = {"cwd": None, "title": "", "prompt": "", "session": None, "rows": []}
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            title = b'"type":"custom-title"' in line
            usage = b'"usage"' in line and b'"assistant"' in line
            user = not out["prompt"] and b'"type":"user"' in line
            if not (title or usage or user):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            out["session"] = out["session"] or d.get("sessionId")
            out["cwd"] = out["cwd"] or d.get("cwd")
            if d.get("type") == "custom-title":
                out["title"] = clean(d.get("customTitle"))
                continue
            m = d.get("message") or {}
            if d.get("type") == "user":
                out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                continue
            u = m.get("usage")
            if d.get("type") != "assistant" or not u or m.get("model") == "<synthetic>":
                continue
            # The main counts leave out calls to the advisor model, which are listed separately.
            calls = [(None, m.get("model"), u)] + [
                (i, x.get("model"), x) for i, x in enumerate(u.get("iterations") or []) if x.get("type") == "advisor_message"]
            for part, model, u in calls:
                out["rows"].append((
                    (m.get("id"), d.get("requestId"), part), pos, epoch(d["timestamp"]), "anthropic", model or "unknown", None,
                    [u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                             "cache_creation_input_tokens")],
                    None, (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0), 1))
    return out


def codex_parent(meta):
    """The thread this one was forked from or started by."""
    source = meta.get("source")
    subagent = source.get("subagent") if isinstance(source, dict) else None
    spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
    return meta.get("forked_from_id") or meta.get("parent_thread_id") or (spawn or {}).get("parent_thread_id")


def parse_codex(path):
    out = {"cwd": None, "title": "", "prompt": "", "account": None, "thread": None, "parent": None, "rows": []}
    model, previous, speed = "unknown", None, 1
    responses, compactions, counted = {}, [], set()

    def add(key, pos, when, u, model, speed):
        read, write = u.get("cached_input_tokens", 0), u.get("cache_write_input_tokens", 0)
        out["rows"].append((key, pos, when, "openai-codex", model, None,
                            [max(u["input_tokens"] - read - write, 0), u["output_tokens"], read, write], None, 0, speed))

    opener = zstd.open if path.endswith(".zst") else open
    with opener(path, "rb") as fh:
        for pos, line in enumerate(fh):
            if not any(k in line for k in (b'"session_meta"', b'"turn_context"', b'"token_count"', b'"role":"user"',
                                           b'"token_usage_record"', b'"compacted"', b'"thread_settings_applied"')):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p, kind = d.get("payload") or {}, d.get("type")
            if kind == "session_meta":
                out["cwd"] = out["cwd"] or p.get("cwd")
                out["account"] = out["account"] or p.get("creator_account_id")
                if not out["thread"]:  # Later ones are the parent's, copied into this log.
                    out["thread"], out["parent"] = p.get("id"), codex_parent(p)
            elif kind == "turn_context":
                model = p.get("model") or model
            elif kind == "token_usage_record":
                responses[p.get("response_id")] = pos, epoch(d["timestamp"]), p["usage"], model, speed
            elif kind == "compacted":
                compactions.append(p.get("compaction_response_id"))
            elif p.get("type") == "thread_settings_applied":
                # OpenAI's priority tier costs twice the standard price.
                speed = 2 if (p.get("thread_settings") or {}).get("service_tier") == "priority" else 1
            elif p.get("role") == "user":
                out["prompt"] = out["prompt"] or prompt_text(p.get("content"))
            elif p.get("type") == "token_count":
                info = p.get("info") or {}
                total, u = info.get("total_token_usage"), info.get("last_token_usage")
                if not total or not u or total == previous:  # Codex repeats the last count on quota updates.
                    continue
                previous = total
                counted.add((u["input_tokens"], u["output_tokens"]))
                # Subagents replay the parent's counts under new timestamps, so the counts themselves are the key.
                add((*sorted(total.items()), *sorted(u.items())), pos, epoch(d["timestamp"]), u, model, speed)
    # Summarising a long thread is a request too, but Codex often logs no count for it.
    for response in set(compactions) & responses.keys():
        pos, when, u, model, speed = responses[response]
        if (u["input_tokens"], u["output_tokens"]) not in counted:
            add(response, pos, when, u, model, speed)
    return out


PARSERS = {"omp": parse_omp, "Claude Code": parse_claude, "Codex": parse_codex}


def parse(job):
    cli, path, stamp = job
    return path, stamp, PARSERS[cli](path)


def log_files():
    sources = {
        "omp": [f"{OMP}/sessions/**/*.jsonl"],
        "Claude Code": [f"{HOME}/.claude/projects/**/*.jsonl"],
        "Codex": [f"{HOME}/.codex/{d}/**/*.jsonl{z}" for d in ("sessions", "archived_sessions") for z in ("", ".zst")],
    }
    for cli, patterns in sources.items():
        for pattern in patterns:
            for path in glob.iglob(pattern, recursive=True):
                try:
                    st = os.stat(path)
                except FileNotFoundError:  # Moved to the archive while listing.
                    continue
                yield cli, path, (st.st_size, st.st_mtime_ns)


def parse_all():
    """Parse only files that changed since the last run. Files the CLIs have deleted stay in the cache, so history stays."""
    cache = {}
    if CACHE.exists():
        version, cache = pickle.loads(CACHE.read_bytes())
        if version != CACHE_VERSION:
            cache = {}
    jobs = list(log_files())
    clis = {path: cli for cli, path, _ in jobs}
    stale = [j for j in jobs if cache.get(j[1], (None, None))[1] != j[2]]
    if len(stale) > 20:
        with Pool() as pool:
            fresh = pool.map(parse, sorted(stale, key=lambda j: -j[2][0]), chunksize=4)
    else:
        fresh = map(parse, stale)
    for path, stamp, parsed in fresh:
        cache[path] = (clis[path], stamp, parsed)
    if stale:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps((CACHE_VERSION, cache)))
        tmp.replace(CACHE)
    return [(cli, path, parsed) for path, (cli, _, parsed) in cache.items()]


# ---------- who paid ----------


class Accounts:
    """Resolve credential ids and pin hashes to emails, using identities omp has recorded."""

    def __init__(self, omp_files):
        self.by_hash, self.by_uuid, self.by_id, self.first_seen = {}, {}, {}, defaultdict(dict)
        if (OMP / "agent.db").exists():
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
        db = sqlite3.connect(f"file:{OMP}/agent.db?mode=ro", uri=True)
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
        return json.loads((HOME / ".claude.json").read_text())["oauthAccount"]["emailAddress"]
    except (OSError, KeyError, ValueError):
        return UNKNOWN


# ---------- naming and pricing ----------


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


def price(p, tokens, hour_writes):
    if not p:
        return [0, 0, 0, 0]
    inp, out, read, write = tokens
    if inp + read + write > p.get("long_over", float("inf")):  # OpenAI charges long prompts 2x input and 1.5x output.
        inp, out, read, write, hour_writes = 2 * inp, 1.5 * out, 2 * read, 2 * write, 2 * hour_writes
    return [inp * p["input"] / 1e6, out * p["output"] / 1e6, read * p["read"] / 1e6,
            ((write - hour_writes) * p.get("write", p["input"]) + hour_writes * p.get("write_1h", p["input"])) / 1e6]


def omp_root(path, omp):
    """Subagent logs live in a folder named after the parent session: walk up to the session the user opened."""
    chain, cwd = [omp[path]["pins"]], omp[path]["cwd"]
    while (parent := os.path.dirname(path) + ".jsonl") in omp:
        path = parent
        chain.append(omp[path]["pins"])
        cwd = cwd or omp[path]["cwd"]
    return path, chain, cwd


def count_requests(files, since=0):
    """Count each request once. Returns ([when, cli, provider, account, model, repo, session, tokens, cost], names)."""
    omp = {path: parsed for cli, path, parsed in files if cli == "omp"}
    accounts, login = Accounts(omp.values()), claude_login()
    prices = json.loads((HERE / "prices.json").read_text())["models"]

    # Log names start with the session's start time, so the session that made a request comes before its forks.
    files.sort(key=lambda f: (os.path.basename(omp_root(f[1], omp)[0] if f[0] == "omp" else f[1]), f[1]))
    parents = {parsed["thread"]: parsed["parent"] for cli, _, parsed in files if cli == "Codex"}
    names = {}
    unique = {}  # Forked sessions copy history: count each request once.
    for cli, path, parsed in files:
        if cli == "omp":
            session, chain, cwd = omp_root(path, omp)
            head = omp[session]
        else:
            session, cwd, head = parsed.get("session") or path, parsed["cwd"], parsed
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
            key, _, when, provider, model, _, tokens, cost, hour_writes, speed = row
            if cli == "omp":
                account = accounts.omp(row, chain)
            elif cli == "Codex":
                key, account = (family, key), accounts.by_uuid.get(parsed["account"], UNKNOWN)
            else:
                account = login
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
        rates = prices.get(model) or prices.get(short) or {}
        # omp logs $0 while it has no price for a new model, and misses the long-prompt rate on some.
        if not cost or not any(cost) or tokens[0] + tokens[2] + tokens[3] > rates.get("long_over", float("inf")):
            estimate = [c * speed for c in price(rates, tokens, hour_writes)]
            cost = max(cost, estimate, key=sum) if cost else estimate
        requests.append((when, cli, provider, account, short, repo, session, tokens, cost))
    return requests, names


def collect():
    started = time.time()
    DATA.mkdir(exist_ok=True)
    files = parse_all()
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
           "titles": [names[s] for s in dims["session"]], "rows": rows}
    tmp = DATA / "usage.tmp"
    tmp.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(DATA / "usage.json")
    print(f"{len(requests):,} requests from {len(files):,} files -> {len(rows):,} rows in {time.time() - started:.1f}s",
          flush=True)


if __name__ == "__main__":
    collect()
