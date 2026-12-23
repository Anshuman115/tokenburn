"""fx. Format from tokscale and agentsview (MIT)."""
import json
from pathlib import Path

from common import clean, folder, json_lines

from .common import Reader, row, session

PROVIDERS = {"gateway": "vercel", "codex": "openai-codex", "grok": "xai"}  # fx's names for its built-in connections.
FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
UNKNOWN = "fx-unknown"


def files():
    root = folder("FX_SESSIONS_DIR", "~/.fx/sessions")
    # fx moves a session to the new format without its usage, so both files of one session count.
    return [f"{root}/*/usage-v2.json", f"{root}/v2/*/log.jsonl"]


def split(tokens):
    """fx's input includes both cache counts. Its output includes reasoning."""
    prompt, output, read, write = tokens
    return [max(prompt - read - write, 0), output, read, write]


def parse_snapshot(path):
    """The old format: one running total per model."""
    usage = json.loads(path.read_bytes())
    about = path.with_name("session.json")
    meta = json.loads(about.read_bytes()) if about.exists() else {}
    sid, snapshot = path.parent.name, usage.get("snapshot") or {}
    when = meta["updated_at_ms"] / 1000 if meta.get("updated_at_ms") else path.stat().st_mtime
    out = session([], id=sid, cwd=meta.get("workspace_root"), title=clean(meta.get("title")))
    for m in snapshot.get("models") or [snapshot]:
        tokens = [m.get(k) or 0 for k in FIELDS]
        if not any(tokens):
            continue
        maker, _, model = (m.get("model") or UNKNOWN).rpartition("/")
        # The cost is what fx's gateway charged. It is 0 for a Codex or Grok subscription.
        charged = m.get("total_cost") if snapshot.get("billing") == "complete" else None
        out["rows"].append(row(("fx", sid, model), when, PROVIDERS.get(maker, maker), model, split(tokens),
                               [0, charged, 0, 0] if charged else None))
    return [out]


def parse_log(path):
    """The new format: running totals. A model_call after each growth says which model caused it."""
    sid = path.parent.name
    out = session([], id=sid)
    total, forked, last = [0, 0, 0, 0], 0, 0
    waiting = []  # (seq, ms, tokens) of each growth without a model call yet, oldest first.

    def add(seq, ms, tokens, provider=None, model=UNKNOWN):
        out["rows"].append(row(("fx", sid, seq), ms / 1000, PROVIDERS.get(provider, provider), model, split(tokens)))

    for d in json_lines(path):
        if d.get("v") not in (1, 2) or d["seq"] <= last:
            continue
        last = d["seq"]
        kind, key, usage = d.get("kind"), d.get("key"), None
        if kind == "session_created":
            out["cwd"] = d.get("workspace")
            forked = (d.get("forked_from") or {}).get("seq", 0)  # Frames up to here are the other session's.
        elif kind == "snapshot":
            state = d.get("state") or {}
            out["title"], usage = clean(state.get("title")), state.get("usage")
        elif kind == "set" and key == "title":
            out["title"] = clean(d.get("value"))
        elif kind == "set" and key == "usage":
            usage = d.get("value")
        elif kind == "item" and d.get("type") == "model_call":
            call = d.get("data") or {}
            model = call.get("served_model") or call.get("routed_model") or call.get("model")
            counts = [call.get("input_tokens") or 0, call.get("output_tokens") or 0]
            match = next((i for i, (_, _, tokens) in enumerate(waiting) if tokens[:2] == counts), None)
            if model and match is not None:
                for older in waiting[:match]:  # Calls come in the same order, so these will get none.
                    add(*older)
                add(d["seq"], call.get("at_ms") or d["ts"], waiting[match][2], call.get("provider"), model)
                del waiting[: match + 1]
        if usage:
            now = [usage.get(k) or 0 for k in FIELDS]
            added = [max(n - t, 0) for n, t in zip(now, total)]
            if d["seq"] > forked and any(added):
                waiting.append((d["seq"], d["ts"], added))
            total = now
    for growth in waiting:
        add(*growth)
    return [out]


def parse(path):
    path = Path(path)
    return (parse_log if path.name == "log.jsonl" else parse_snapshot)(path)


def beside(path):
    return [Path(path).with_name("session.json")] if path.endswith("usage-v2.json") else []


READERS = [Reader("fx", files, parse, beside)]
