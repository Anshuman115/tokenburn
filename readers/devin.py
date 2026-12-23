"""Devin CLI. Format from codeburn and tokscale (MIT)."""
import json
import re
from pathlib import Path

from common import app_support, clean, database, epoch, folder, json_lines, maker

from .common import Reader, row, session


def files():
    roots = {folder("XDG_DATA_HOME", "~/.local/share"), app_support("")}  # The second is for Windows and some Macs.
    return [f"{root}/devin/cli/{name}" for root in roots for name in ("sessions.db", "sessions/*/log.jsonl")]


def details(path):
    """The model, title and folder of a log.jsonl."""
    return [str(Path(path).with_name("meta.json"))] if path.endswith("log.jsonl") else []


def usable(model):
    """Devin also logs internal ids and the name of its model router, which are not models."""
    if not model or re.match(r"(?i)MODEL_|adaptive$|fusion(-|$)", model):
        return None
    return re.sub(r"^(gpt|swe)-(\d+)-(\d)(?=-|$)", r"\1-\2.\3", model)  # Devin writes gpt-5.3-codex as gpt-5-3-codex.


def add(out, node, metadata, session_model, fallback):
    u = metadata.get("metrics") or {}
    # input_tokens already leaves out the cache.
    tokens = [u.get(f"{k}_tokens") or 0 for k in ("input", "output", "cache_read", "cache_creation")]
    if any(tokens):
        model = usable(metadata.get("generation_model")) or usable(session_model) or "devin"
        # Retries of one request are separate nodes with the same request id. Both log formats share the ids.
        key = (out["id"], metadata.get("request_id") or f"node:{node}")
        out["rows"].append(row(key, epoch(metadata.get("created_at") or fallback), maker(model, "devin"), model, tokens))


def parse(path):
    return parse_database(path) if path.endswith(".db") else parse_log(path)


def parse_database(path):
    """Hidden sessions are read too: the user removed them from the list, but they were paid for."""
    sessions = []
    db = database(path)
    try:
        for s in db.execute("select id, working_directory, model, title from sessions"):
            out = session([], id=s["id"], cwd=s["working_directory"], title=clean(s["title"]))
            nodes = db.execute("""select node_id, created_at, json_extract(chat_message, '$.metadata') as metadata
                                  from message_nodes where session_id = ?
                                  and json_extract(chat_message, '$.role') = 'assistant' order by node_id""", (s["id"],))
            for node in nodes:
                add(out, node["node_id"], json.loads(node["metadata"] or "{}"), s["model"], node["created_at"])
            sessions.append(out)
    finally:
        db.close()
    return sessions


def parse_log(path):
    try:
        meta = json.loads(Path(details(path)[0]).read_text(encoding="utf-8"))
    except FileNotFoundError:
        meta = {}
    out = session([], id=meta.get("id") or Path(path).parent.name, cwd=meta.get("working_directory"),
                  title=clean(meta.get("title")))
    nodes = {}  # The log only appends, so the last copy of a node is the current one.
    for d in json_lines(path):
        if d.get("kind") == "node" and d.get("node"):
            nodes[d["node"].get("id")] = d
    for ident, d in nodes.items():
        message = d["node"].get("message") or {}
        if message.get("role") == "assistant":
            add(out, ident, message.get("metadata") or {}, meta.get("model"), d.get("at"))
    return [out]


READERS = [Reader("Devin", files, parse, beside=details)]
