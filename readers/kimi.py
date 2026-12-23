"""Kimi CLI, Kimi Code and Kimi Work. Format from tokscale, codeburn and agentsview (MIT)."""
import hashlib
import json
import tomllib
from pathlib import Path

from common import app_support, clean, epoch, folder, json_lines, setting

from .common import Reader, prompt_text, row, session


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}


# ---------- Kimi CLI ----------


def cli_files():
    root = folder("KIMI_SHARE_DIR", "~/.kimi")
    return [f"{root}/sessions/*/*/{agent}wire.jsonl" for agent in ("", "subagents/*/")]


def cli_folders(path):
    """(session folder, Kimi's data folder)"""
    path = Path(path)
    chat = path.parents[2] if path.parents[1].name == "subagents" else path.parent
    return chat, chat.parents[2]


def cli_beside(path):
    chat, root = cli_folders(path)
    return [chat / "state.json", root / "config.toml", root / "kimi.json"]


def cli_model(root):
    """The log usually names no model, so take the configured one."""
    try:
        config = tomllib.loads((root / "config.toml").read_text())
    except FileNotFoundError:
        config = {}
    name = config.get("default_model")
    return setting("KIMI_MODEL_NAME") or config.get("models", {}).get(name, {}).get("model") or name or "kimi-for-coding"


def cli_project(root, name):
    """kimi.json lists the project paths. Session folders are named after the hash of one, with the host before it if remote."""
    for work in read_json(root / "kimi.json").get("work_dirs") or []:
        digest = hashlib.md5(work["path"].encode()).hexdigest()
        if name in (digest, f"{work.get('kaos')}_{digest}"):
            return work["path"]
    return None


def cli_parse(path):
    chat, root = cli_folders(path)
    model, prompt, replies = cli_model(root), "", {}
    for d in json_lines(path):
        message = d.get("message") or {}
        kind, payload = message.get("type"), message.get("payload") or {}
        if kind == "TurnBegin":
            prompt = prompt or prompt_text(payload.get("user_input"))
        elif kind == "StatusUpdate" and (u := payload.get("token_usage")):
            tokens = [u.get(k) or 0 for k in ("input_other", "output", "input_cache_read", "input_cache_creation")]
            # A forked session repeats its parent's messages, so the key does not name the session.
            key = payload.get("message_id") or (d["timestamp"], *tokens)
            # One reply can report more than once, with growing counts.
            if any(tokens) and (key not in replies or sum(tokens) >= sum(replies[key][6])):
                replies[key] = row(key, epoch(d["timestamp"]), "kimi-code", payload.get("model") or model, tokens)
    title = clean(read_json(chat / "state.json").get("custom_title"))
    return [session(list(replies.values()), chat.name, cli_project(root, chat.parent.name), title, prompt)]


# ---------- Kimi Code and Kimi Work ----------


def code_files():
    return [f"{folder('KIMI_CODE_HOME', '~/.kimi-code')}/sessions/*/*/agents/*/wire.jsonl"]


def code_beside(path):
    return [Path(path).parents[2] / "state.json"]


def code_parse(path):
    path = Path(path)
    agent, chat = path.parent.name, path.parents[2]
    names, latest, rows, prompt = {}, None, [], ""
    for d in json_lines(path):
        kind = d.get("type")
        if d.get("agentId") not in (None, agent):  # Copied from another agent's log.
            continue
        if kind == "turn.prompt":
            prompt = prompt or prompt_text(d.get("input"))
        elif kind == "llm.request":
            latest = names[d.get("modelAlias")] = d.get("model")
        # "session" records are running totals. Counting them would double the turns.
        elif kind == "usage.record" and d.get("usageScope") == "turn":
            tokens = [d["usage"].get(k) or 0 for k in ("inputOther", "output", "inputCacheRead", "inputCacheCreation")]
            name = (d.get("model") or "").removeprefix("kimi-code/")
            # "__name__" stands for a model set at run time, so take the one last requested.
            model = names.get(d.get("model")) or (name if name and not name.startswith("__") else latest)
            if any(tokens):
                # A forked session copies the log, so the time and the counts identify the request.
                rows.append(row((d["time"], *tokens), epoch(d["time"]), "kimi-code", model, tokens))
    state = read_json(chat / "state.json")
    return [session(rows, chat.name, state.get("workDir") or state.get("cwd"), clean(state.get("title")), prompt)]


def work_files():
    """Kimi's desktop app runs Kimi Code with a home of its own. Its data folder can be moved on Windows."""
    moved = read_json(app_support("kimi-desktop") / "daimon-storage.json").get("shareDir")
    shares = [app_support("kimi-desktop") / "daimon-share"] + ([Path(moved)] if moved else [])
    return [f"{share}/daimon/runtime/kimi-code/home/sessions/*/*/{agent}wire.jsonl"
            for share in shares for agent in ("", "agents/*/")]


def in_agents(path):
    """Older Work sessions have no agents folder and keep one log, in Kimi CLI's format."""
    return Path(path).parents[1].name == "agents"


def work_beside(path):
    return code_beside(path) if in_agents(path) else cli_beside(path)


def work_parse(path):
    return code_parse(path) if in_agents(path) else cli_parse(path)


READERS = [Reader("Kimi CLI", cli_files, cli_parse, cli_beside), Reader("Kimi Code", code_files, code_parse, code_beside),
           Reader("Kimi Work", work_files, work_parse, work_beside)]
