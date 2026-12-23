"""Kiro CLI and Kiro IDE. Format from tokscale and codeburn (MIT).

Kiro bills in credits. Its default model logs no token counts, or only zeros, so most turns have a cost and no tokens.
"""
import json
from pathlib import Path

from common import HOME, app_support, database, epoch, folder, json_lines

from .common import Reader, prompt_text, row, session
from .copilot import model_name

CREDIT_USD = 0.04  # A credit beyond the plan costs this: kiro.dev/pricing, quoted in codeburn's docs/providers/kiro.md.
HASH = "[0-9a-f]" * 32


def cli_files():
    databases = {app_support("kiro-cli"), HOME / ".local/share/kiro-cli"}
    return [f"{folder('KIRO_HOME', '~/.kiro')}/sessions/cli/*.json", *(f"{d}/data.sqlite3" for d in databases)]


def ide_files():
    sessions = f"{folder('KIRO_HOME', '~/.kiro')}/sessions"
    storage = "User/globalStorage/kiro.kiroagent"
    return [f"{sessions}/sess_*/messages.jsonl", f"{sessions}/*/sess_*/messages.jsonl",
            f"{app_support('Kiro')}/{storage}/{HASH}/{HASH}/*", f"{HOME}/.kiro-server/data/{storage}/{HASH}/{HASH}/*"]


def credits(entries, field):
    return sum(e.get(field) or 0 for e in entries or [] if e.get("unit") == "credit")


def add(out, key, when, model, counts, spent):
    if when and (any(counts) or spent):
        out["rows"].append(row(key, when, "kiro", model_name(model or "auto"), counts,
                               [0, spent * CREDIT_USD, 0, 0] if spent else None))


# ---------- the CLI ----------


def cli_log(path):
    """The messages. The .json file beside them has the usage."""
    return [str(Path(path).with_suffix(".jsonl"))] if path.endswith(".json") else []


def parse_cli(path):
    if path.endswith(".sqlite3"):
        return parse_database(path)
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    state = d.get("session_state") or {}
    model = ((state.get("rts_model_state") or {}).get("model_info") or {}).get("model_id")
    ident = d.get("session_id") or Path(path).stem
    out = session([], id=ident, cwd=d.get("cwd"), title=d.get("title") or "", prompt=first_prompt(cli_log(path)[0]))
    turns = (state.get("conversation_metadata") or {}).get("user_turn_metadatas") or []
    for i, turn in enumerate(turns):
        counts = [turn.get(f"{k}_token_count") or 0 for k in ("input", "output", "cache_read_input", "cache_write_input")]
        add(out, (ident, i), epoch(turn.get("end_timestamp") or d.get("created_at")), model, counts,
            credits(turn.get("metering_usage"), "value"))
    return [out]


def first_prompt(log):
    if Path(log).exists():
        for entry in json_lines(log):
            if entry.get("kind") == "Prompt":
                content = (entry.get("data") or {}).get("content") or []
                prompt = prompt_text([{"text": c.get("data")} for c in content if c.get("kind") == "text"])
                if prompt:
                    return prompt
    return ""


def parse_database(path):
    db = database(path)
    try:
        return [conversation(*found) for found in
                db.execute("select key, conversation_id, value, created_at from conversations_v2")]
    finally:
        db.close()


def conversation(cwd, ident, value, created):
    d = json.loads(value)
    model = (d.get("model_info") or {}).get("model_id")
    out = session([], id=ident, cwd=cwd)
    turns, when = [], epoch(created)
    for i, turn in enumerate(d.get("history") or []):
        meta = turn.get("request_metadata") or {}
        usage = meta.get("token_usage") or meta
        when = epoch(meta.get("request_start_timestamp_ms")) or when
        counts = [usage.get("input_tokens") or 0, (usage.get("output_tokens") or 0) + (usage.get("reasoning_tokens") or 0),
                  usage.get("cache_read_input_tokens") or 0, usage.get("cache_write_input_tokens") or 0]
        if any(counts):
            turns.append((i, when, counts))
    # One credit total covers the conversation. Shared by tokens, so no turn is also priced from the table.
    spent = credits((d.get("user_turn_metadata") or {}).get("usage_info"), "value")
    total = sum(sum(counts) for _, _, counts in turns)
    for i, at, counts in turns:
        add(out, (ident, i), at, model, counts, spent * sum(counts) / total)
    if not turns:
        add(out, (ident, "credits"), when, model, [0, 0, 0, 0], spent)
    return out


# ---------- the IDE ----------


def ide_details(path):
    """The model, title and folder of a messages.jsonl."""
    return [str(Path(path).with_name("session.json"))] if path.endswith("messages.jsonl") else []


def parse_ide(path):
    if not path.endswith("messages.jsonl"):
        return parse_execution(path)
    try:
        meta = json.loads(Path(ide_details(path)[0]).read_text(encoding="utf-8"))
    except FileNotFoundError:
        meta = {}
    ident = meta.get("id") or Path(path).parent.name
    out = session([], id=ident, cwd=(meta.get("workspacePaths") or [None])[0], title=meta.get("title") or "")
    totals, turn = {}, 0
    for event in json_lines(path):
        payload = event.get("payload") or {}
        kind = payload.get("type")
        if kind == "user":
            out["prompt"] = out["prompt"] or prompt_text(payload.get("content"))
        elif kind == "turn_end":
            turn += 1
        elif kind == "usage_summary":  # A turn's total, so a repeated summary replaces it.
            totals[payload.get("executionId") or turn] = (event.get("timestamp"),
                                                          credits(payload.get("promptTurnSummaries"), "usage"))
    for key, (when, spent) in totals.items():
        add(out, (ident, key), epoch(when), meta.get("modelId"), [0, 0, 0, 0], spent)
    return [out]


def parse_execution(path):
    """One turn of an older IDE, in a file without an ending."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    ident = d.get("chatSessionId") or Path(path).parent.name
    out = session([], id=ident)
    model = (d.get("completionOptions") or {}).get("modelId") or d.get("modelId")
    add(out, (ident, d.get("executionId") or Path(path).name), epoch(d.get("startTime")), model, [0, 0, 0, 0],
        credits(d.get("usageSummary"), "usage"))
    return [out]


READERS = [Reader("Kiro CLI", cli_files, parse_cli, beside=cli_log),
           Reader("Kiro IDE", ide_files, parse_ide, beside=ide_details)]
