"""OpenClaw and QClaw. Format from tokscale, codeburn and agentsview (MIT)."""
import glob
import json
import os
from contextlib import closing
from pathlib import Path

from common import HOME, columns, database, epoch

from . import codex
from .codex import zstd
from .common import Reader, prompt_text, row, session
from .pi import amounts

# OpenClaw can run Codex, which then keeps its rollouts in the agent's own folder.
CODEX_HOMES = ("agent/codex-home", "agent/cli-auth/codex/*")


def log_lines(path):
    """(session id, line, time to use if the line has none). A log is one session, so its id can stay None."""
    changed = os.path.getmtime(path)
    with (zstd.open if path.endswith(".zst") else open)(path, "rb") as fh:
        for line in fh:
            yield None, line, changed


def database_lines(path):
    with closing(database(path)) as db:
        if columns(db, "transcript_events"):
            for r in db.execute("select * from transcript_events order by session_id, seq"):
                line = r["event_json"]
                if line is None and zstd and "event_zstd" in r.keys():
                    line = zstd.decompress(r["event_zstd"])
                if line:
                    yield r["session_id"], line, r["created_at"]
        if columns(db, "session_transcript_archives"):  # Older history, moved out of the live table.
            for r in db.execute("select * from session_transcript_archives order by session_id, generation"):
                blob = r["archive_blob"]
                if r["encoding"] == "zstd":
                    if not zstd:
                        continue
                    blob = zstd.decompress(blob)
                for line in blob.splitlines():
                    yield r["session_id"], line, r["created_at"]


def codex_threads(path):
    """The Codex threads whose own rollouts are counted, by OpenClaw or by Codex. A rollout's name ends in its thread id."""
    agent = next(folder for folder in Path(path).parents if folder.parent.name == "agents")
    patterns = codex.files() + [f"{glob.escape(str(agent))}/{home}/**/rollout-*.jsonl*" for home in CODEX_HOMES]
    return {Path(found).name.split(".jsonl")[0][-36:] for pattern in patterns for found in glob.iglob(pattern, recursive=True)}


def parse(path):
    if path.endswith(".zst") and not zstd:
        return []
    if "codex-home" in Path(path).parts or "cli-auth" in Path(path).parts:
        [out] = codex.parse(path)
        return [{**out, "account": None}]  # An OpenAI id, which says nothing about OpenClaw's own login.
    found, models, threads = {}, {}, None
    for pos, (name, line, stored) in enumerate((database_lines if path.endswith(".sqlite") else log_lines)(path)):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        out = found.setdefault(name, session([], id=name))
        kind, m = d.get("type"), d.get("message") or {}
        if kind == "session":
            out["id"], out["cwd"] = name or d.get("id"), d.get("cwd")
        named = d if kind == "model_change" else d.get("data") if d.get("customType") == "model-snapshot" else None
        if named:
            models[name] = named.get("modelId"), named.get("provider")
        if m.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
        if kind != "message" or not m.get("usage"):
            continue
        model, provider = models.get(name, (None, None))
        model, provider = m.get("model") or model, m.get("provider") or provider
        # Copies written for chat delivery repeat a reply's usage without a model request.
        if m.get("api") == "openclaw-transcript" or (
                provider == "openclaw" and model in ("delivery-mirror", "gateway-injected")):
            continue
        models[name] = model, provider
        # "codex-app-server:<thread>:<turn>:assistant" repeats the last response of a Codex turn. The rollout has them all.
        origin = (m.get("idempotencyKey") or "").split(":")
        if origin[0] == "codex-app-server":
            threads = codex_threads(path) if threads is None else threads
            if origin[1] in threads:
                continue
        tokens, cost = amounts(m["usage"])
        if not any(tokens):
            continue
        # The same event is in the log, the database and backup copies. Their fallback times differ, so the key has none.
        own = m.get("timestamp") or d.get("timestamp")
        out["rows"].append(row((d.get("id") or out["id"], own, *tokens), epoch(own or stored), provider, model, tokens, cost,
                               pos=pos))
    return list(found.values())


def files(*roots):
    # Deleted and reset sessions stay as *.jsonl.deleted.<time> and *.jsonl.reset.<time>.
    codex_logs = [f"{home}/{kind}/**/*.jsonl*" for home in CODEX_HOMES for kind in ("sessions", "archived_sessions")]
    return [f"{root}/*/{pattern}" for root in roots
            for pattern in ("sessions/**/*.jsonl*", "session-sqlite-import-archive/*.jsonl*", "agent/openclaw-agent.sqlite",
                            *codex_logs)]


READERS = [
    Reader("OpenClaw", lambda: files(*(HOME / f".{name}/agents" for name in
                                       ("openclaw", "clawdbot", "moltbot", "moldbot", "kimi_openclaw"))), parse),
    Reader("QClaw", lambda: files(HOME / ".qclaw/agents"), parse),
]
