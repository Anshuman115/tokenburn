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
CACHE_VERSION = 2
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
# row = (dedupe key, position, epoch, provider, model, credential id, tokens[in, out, read, write], cost[4] or None, 1h writes)


def parse_omp(path):
    out = {"cwd": None, "title": "", "prompt": "", "pins": defaultdict(list), "rows": []}
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            head = line[:40]
            if head.startswith(b'{"type":"session"'):
                d = json.loads(line)
                out["cwd"] = d.get("cwd")
                out["title"] = out["title"] or clean(d.get("title"))
            elif head.startswith(b'{"type":"title'):
                out["title"] = clean(json.loads(line).get("title")) or out["title"]
            elif head.startswith(b'{"type":"credential_pin"'):
                d = json.loads(line)
                out["pins"][d["provider"]].append((pos, d["hash"]))
            elif head.startswith((b'{"type":"message"', b'{"type":"model_usage"')):
                user = not out["prompt"] and b'"role":"user"' in line
                if not user and b'"usage":{' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:  # A line still being written by a live session.
                    continue
                m = d.get("message", d)
                if m.get("role") == "user":
                    out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                    continue
                u = m.get("usage")
                if not u or (d["type"] == "message" and m.get("role") != "assistant"):
                    continue
                c = u.get("cost") or {}
                out["rows"].append((
                    (d["id"], d["timestamp"]), pos, epoch(d["timestamp"]), m.get("provider") or "unknown",
                    m.get("model") or "unknown", m.get("credentialId"),
                    [u.get(k, 0) for k in ("input", "output", "cacheRead", "cacheWrite")],
                    [c.get(k, 0) or 0 for k in ("input", "output", "cacheRead", "cacheWrite")], 0))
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
            out["rows"].append((
                (m.get("id"), d.get("requestId")), pos, epoch(d["timestamp"]), "anthropic", m.get("model"), None,
                [u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                         "cache_creation_input_tokens")],
                None, (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)))
    return out


def parse_codex(path):
    out = {"cwd": None, "title": "", "prompt": "", "account": None, "rows": []}
    model, previous = "unknown", None
    opener = zstd.open if path.endswith(".zst") else open
    with opener(path, "rb") as fh:
        for pos, line in enumerate(fh):
            if not any(k in line for k in (b'"session_meta"', b'"turn_context"', b'"token_count"', b'"role":"user"')):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p, kind = d.get("payload") or {}, d.get("type")
            if kind == "session_meta":
                out["cwd"] = out["cwd"] or p.get("cwd")
                out["account"] = out["account"] or p.get("creator_account_id")
            elif kind == "turn_context":
                model = p.get("model") or model
            elif p.get("role") == "user":
                out["prompt"] = out["prompt"] or prompt_text(p.get("content"))
            elif p.get("type") == "token_count":
                info = p.get("info") or {}
                total, u = info.get("total_token_usage"), info.get("last_token_usage")
                if not total or not u or total == previous:  # Codex repeats the last count on quota updates.
                    continue
                previous = total
                read, write = u.get("cached_input_tokens", 0), u.get("cache_write_input_tokens", 0)
                # Subagents replay the parent's counts under new timestamps, so the counts themselves are the key.
                out["rows"].append((
                    (*sorted(total.items()), *sorted(u.items())), pos, epoch(d["timestamp"]), "openai-codex", model, None,
                    [max(u["input_tokens"] - read - write, 0), u["output_tokens"], read, write], None, 0))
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
                st = os.stat(path)
                yield cli, path, (st.st_size, st.st_mtime_ns)


def parse_all():
    """Parse only files that changed since the last run."""
    cache = {}
    if CACHE.exists():
        version, cache = pickle.loads(CACHE.read_bytes())
        if version != CACHE_VERSION:
            cache = {}
    jobs = list(log_files())
    stale = [j for j in jobs if cache.get(j[1], (None,))[0] != j[2]]
    if len(stale) > 20:
        with Pool() as pool:
            fresh = pool.map(parse, sorted(stale, key=lambda j: -j[2][0]), chunksize=4)
    else:
        fresh = map(parse, stale)
    for path, stamp, parsed in fresh:
        cache[path] = (stamp, parsed)
    cache = {path: cache[path] for _, path, _ in jobs}
    if stale:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps((CACHE_VERSION, cache)))
        tmp.replace(CACHE)
    return [(cli, path, cache[path][1]) for cli, path, _ in jobs]


# ---------- who paid ----------


class Accounts:
    """Resolve credential ids and pin hashes to emails, using identities omp has recorded."""

    def __init__(self, omp_files):
        db = sqlite3.connect(f"file:{OMP}/agent.db?mode=ro", uri=True)
        self.by_hash, self.by_uuid, self.first_seen = {}, {}, defaultdict(dict)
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
        # Ids change on every login. An old id belongs to the account whose pin it appears under most often.
        votes = defaultdict(Counter)
        for parsed in omp_files:
            for row in parsed["rows"]:
                pin = self.pinned(parsed["pins"], row[3], row[1])
                if row[5] is not None and pin in self.by_hash:
                    votes[(row[3], row[5])][self.by_hash[pin]] += 1
        for key, count in votes.items():
            self.by_id.setdefault(key, count.most_common(1)[0][0])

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
        known = [e for e, first in self.first_seen[provider].items() if first <= when + 86400]
        if len(known) == 1:
            return known[0]
        pin = self.pinned(chain[0], provider, pos)
        if pin is None:
            above = {h for pins in chain[1:] for _, h in pins.get(provider, [])}
            pin = above.pop() if len(above) == 1 else None
        return self.by_hash.get(pin, UNKNOWN)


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


def price(prices, model, tokens, hour_writes):
    p = prices.get(model)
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


def collect():
    started = time.time()
    DATA.mkdir(exist_ok=True)
    files = parse_all()
    omp = {path: parsed for cli, path, parsed in files if cli == "omp"}
    accounts, login = Accounts(omp.values()), claude_login()
    prices = json.loads((HERE / "prices.json").read_text())["models"]

    # Log names start with the session's start time, so the session that made a request comes before its forks.
    files.sort(key=lambda f: (os.path.basename(omp_root(f[1], omp)[0] if f[0] == "omp" else f[1]), f[1]))
    names = {}
    unique = {}  # Forked sessions copy history: count each request once.
    for cli, path, parsed in files:
        if cli == "omp":
            session, chain, cwd = omp_root(path, omp)
            head = omp[session]
        else:
            session, cwd, head = parsed.get("session") or path, parsed["cwd"], parsed
        if not parsed["rows"]:
            continue
        repo = repo_name(cwd)
        if head["title"] or session not in names:
            names[session] = head["title"] or head["prompt"] or "Untitled"
        for row in parsed["rows"]:
            key, _, when, provider, model, _, tokens, cost, hour_writes = row
            old = unique.get((cli, key))
            if cli == "omp":
                account = accounts.omp(row, chain)
                # omp logs $0 while it has no price for a new model, and misses the long-prompt rate on some.
                prompt = tokens[0] + tokens[2] + tokens[3]
                if not any(cost) or prompt > prices.get(model, {}).get("long_over", float("inf")):
                    cost = max(cost, price(prices, model, tokens, hour_writes), key=sum)
                if old:  # Copies can differ: some carry the cost or the account and others do not.
                    account = account if old[3] == UNKNOWN else old[3]
                    unique[(cli, key)] = (*old[:3], account, *old[4:8], max(old[8], cost, key=sum))
                    continue
            else:
                if old and old[7][1] >= tokens[1]:  # Claude Code logs partial counts first.
                    continue
                account = login if cli == "Claude Code" else accounts.by_uuid.get(parsed["account"], UNKNOWN)
                cost = price(prices, model, tokens, hour_writes)
            unique[(cli, key)] = (int(when // BUCKET), cli, provider, account, model.rsplit("/", 1)[-1], repo, session,
                                  tokens, cost)

    cube = defaultdict(lambda: [0] * 9)
    for *key, tokens, cost in unique.values():
        cell = cube[tuple(key)]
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
    print(f"{len(unique):,} requests from {len(files):,} files -> {len(rows):,} rows in {time.time() - started:.1f}s",
          flush=True)


if __name__ == "__main__":
    collect()
