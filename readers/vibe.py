"""Mistral Vibe. Format from tokscale, codeburn and agentsview (MIT).

Vibe 1.x wrote one session_*.json for each session, and 2.x a folder with a meta.json. Both hold the session's totals.
Current versions keep the totals in a store of snapshots with a journal, next to a meta.json without them.
"""
import json
import tomllib
from pathlib import Path

from common import clean, epoch, folder, json_lines

from .common import Reader, row, session

NAME = "Mistral Vibe"
DEFAULT_MODEL = "mistral-medium-3.5"


def home():
    return folder("VIBE_HOME", "~/.vibe")


def files():
    # A subagent's session in the store has no meta.json, and a session in its first turn has no CURRENT.
    return [f"{home()}/logs/session/{name}" for name in ("session_*.json", "**/meta.json", "unified/*/CURRENT")]


def beside(path):
    path = Path(path)
    if path.name not in ("meta.json", "CURRENT"):
        return []
    others = [path.with_name(name) for name in ("meta.json", "CURRENT") if name != path.name]
    return [home() / "config.toml", *others, *path.parent.glob("journal/*.jsonl")]


def configured_model():
    """The model of a session that has not chosen one."""
    try:
        return tomllib.loads((home() / "config.toml").read_text()).get("active_model")
    except FileNotFoundError:
        return None


def snapshot(chat):
    """(session, settings) as last saved in full. CURRENT names the newest save, and each save is a new folder."""
    try:
        current = json.loads((chat / "CURRENT").read_bytes())
    except FileNotFoundError:
        return {}, {}
    saved = chat / "generations" / current["generation"]
    state, runtime = (json.loads((saved / name).read_bytes()) for name in ("projection-state.json", "runtime-state.json"))
    return state["snapshot"]["session"], runtime.get("session_metadata") or {}


def journal(chat):
    """(running totals, tokens of single calls) from what happened since the snapshot. Older parts are deleted."""
    totals, calls = [], [0, 0, 0, 0]
    for segment in sorted(chat.glob("journal/*.jsonl")):
        for d in json_lines(segment):
            kind, payload = d.get("type"), d.get("payload") or {}
            if kind == "projection_advanced":
                totals.append(payload["snapshot"]["session"].get("tokenUsage"))
            elif kind == "projection_delta":
                totals += [op["state"]["session"].get("tokenUsage") for op in payload["delta"] if op.get("op") == "set_envelope"]
            elif kind == "action_result" and payload["result"].get("type") == "completion_succeeded":
                usage = payload["result"]["result"].get("usage") or {}
                fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")
                calls = [n + (usage.get(k) or 0) for n, k in zip(calls, fields)]
    return totals, calls


def store_usage(chat, saved):
    """[input with cache reads and writes, output, cache read, cache write]"""
    totals, calls = journal(chat)
    totals = [t for t in (saved.get("tokenUsage"), *totals) if t]
    if not totals:
        return calls
    fields = ("inputTokens", "outputTokens", "cachedInputTokens")
    return [max(t.get(k) or 0 for t in totals) for k in fields] + calls[3:]  # Only single calls name cache writes.


def parse(path):
    path = Path(path)
    chat, saved, settings, cost = path.parent, {}, {}, None
    if path.name == "CURRENT":
        meta_file = chat / "meta.json"
        meta = json.loads(meta_file.read_bytes()) if meta_file.exists() else {}
    elif path.name == "meta.json" and (chat / "CURRENT").exists():
        return []  # Read through CURRENT.
    else:
        meta = json.loads(path.read_bytes())
        meta = meta.get("metadata") or meta  # Vibe 1.x.
    config = meta.get("config") or {}
    model = config.get("active_model")
    if stats := meta.get("stats"):
        inp, out, read = (stats.get(f"session_{k}_tokens") or 0 for k in ("prompt", "completion", "cached"))
        write = 0
        if stats.get("session_cost"):  # It is 0 if Vibe has no price for the model.
            cost = [0, stats["session_cost"], 0, 0]
    else:
        saved, settings = snapshot(chat)
        inp, out, read, write = store_usage(chat, saved)
        model = settings.get("active_model") or model
        if not model and (parent := settings.get("parent_session_id")):  # A subagent runs its parent's model.
            model = snapshot(chat.parent / parent)[1].get("active_model")
    if not (inp or out):
        return []
    model = model or configured_model() or DEFAULT_MODEL
    models = config.get("models") or []  # A list in older versions, else an object with the alias as key.
    entries = models.values() if isinstance(models, dict) else models
    provider = next((m.get("provider") for m in entries if m.get("alias") == model), None) or "mistral"
    sid = meta.get("session_id") or chat.name
    # The totals have no times of their own. Resuming a session moves its end but not its start.
    when = epoch(meta.get("start_time") or saved.get("createdAt"))
    cwd = meta.get("origin_directory") or (meta.get("environment") or {}).get("working_directory") or settings.get("cwd")
    return [session([row(("vibe", sid), when, provider, model, [max(inp - read - write, 0), out, read, write], cost)],
                    sid, cwd, clean(meta.get("title") or saved.get("title")))]


READERS = [Reader(NAME, files, parse, beside)]
