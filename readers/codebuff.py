"""Codebuff and Freebuff Desktop. Format from agentsview, ccusage and codeburn (MIT).

The Freebuff terminal app shares Codebuff's folder but logs no usage, so only Freebuff Desktop is read.
"""
import json
import re
from pathlib import Path

from common import HOME, clean, database, epoch, folder, maker, setting

from .common import Reader, prompt_text, row, session

CREDIT_USD = 0.01  # Codebuff's pay-as-you-go price of one credit, from codeburn's docs/providers/codebuff.md.


def model_name(chosen, run):
    """The model of a run, or else the name of its agent, such as "base2-deepseek"."""
    state, inference = run.get("sessionState") or {}, run.get("inference") or {}
    agent = (state.get("mainAgentState") or {}).get("agentType")
    template = ((state.get("fileContext") or {}).get("agentTemplates") or {}).get(agent) or {}
    own_key = inference.get("model") if inference.get("source") == "byok" else None
    for name in (chosen, own_key, template.get("model")):
        if name and not re.match(r"fbm1\.|m-[0-9a-f]{10}$", name):  # The server's secret names for a model.
            return name
    return agent


# ---------- Codebuff ----------


def files():
    custom = setting("FREEBUFF_CONFIG_DIR")
    roots = [Path(custom).expanduser()] if custom else [
        HOME / ".config" / name for name in ("manicode", "manicode-dev", "manicode-staging")]
    return [f"{root}/projects/*/chats/*/chat-messages.json" for root in roots]


def run_file(path):
    """The state after the last prompt: the folder, and the only credits older versions log."""
    return [str(Path(path).with_name("run-state.json"))]


def counts(usage):
    """[fresh input, output, cache read, cache write], in Codebuff's own spelling or in OpenAI's."""
    if "prompt_tokens" in usage:
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return [usage["prompt_tokens"] - cached, usage.get("completion_tokens") or 0, cached, 0]
    return [usage.get(k) or 0 for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")]


def message_usage(meta):
    """The token counts and the model of one reply. Current versions log neither, unless the user brings a key."""
    run = meta.get("runState") or {}
    if meta.get("usage"):
        return counts(meta["usage"]), model_name(meta.get("model"), run)
    # The state holds the whole history, so only its newest counted reply belongs to this message.
    agent = (run.get("sessionState") or {}).get("mainAgentState") or {}
    for entry in reversed(agent.get("messageHistory") or []):
        logged = (entry.get("providerOptions") or {}).get("codebuff") or {}
        if entry.get("role") == "assistant" and logged.get("usage"):
            return counts(logged["usage"]), model_name(meta.get("model") or logged.get("model"), run)
    return [0, 0, 0, 0], model_name(meta.get("model"), run)


def parse(path):
    chat = Path(path).parent
    project = chat.parent.parent
    ident = f"{project.parent.parent.name}/{project.name}/{chat.name}"  # The same chat name can exist in every channel.
    started = epoch(re.sub(r"(T\d\d)-(\d\d)-", r"\1:\2:", chat.name))
    with open(path, encoding="utf-8") as fh:
        messages = json.load(fh)
    try:
        run = json.loads(Path(run_file(path)[0]).read_text(encoding="utf-8"))
    except FileNotFoundError:
        run = {}
    state = run.get("sessionState") or {}
    out = session([], id=ident, cwd=(state.get("fileContext") or {}).get("cwd") or project.name)

    def add(key, when, tokens, model, credits):
        if any(tokens) or credits:
            out["rows"].append(row((ident, key), when, maker(model or "", "codebuff"), model, tokens,
                                   [0, credits * CREDIT_USD, 0, 0] if credits else None))

    replies = [m for m in messages if (m.get("variant") or m.get("role")) in ("ai", "agent", "assistant")]
    out["prompt"] = next(filter(None, (prompt_text(m.get("content")) for m in messages if m.get("variant") == "user")), "")
    for i, m in enumerate(replies):
        try:
            when = epoch(m.get("timestamp")) or started
        except ValueError:  # Current versions store only the clock time, like "03:04 PM".
            when = started
        add(m.get("id") or i, when, *message_usage(m.get("metadata") or {}), m.get("credits"))
    if not any("credits" in m for m in replies):
        spent = (state.get("mainAgentState") or {}).get("creditsUsed")
        add("last prompt", started, [0, 0, 0, 0], model_name(None, run), spent)
    return [out]


# ---------- Freebuff Desktop ----------


def desktop_files():
    return [f"{folder('FREEBUFF_DESKTOP_DIR', '~/.config/freebuff-desktop/projects')}/*/desktop-v2.db"]


def desktop_parse(path):
    db = database(path)
    try:
        return [desktop_thread(db, thread) for thread in
                db.execute("select id, project_path, title, model, harness_state from threads")]
    finally:
        db.close()


def desktop_thread(db, thread):
    title = "" if thread["title"] == "New thread" else clean(thread["title"])
    out = session([], id=thread["id"], cwd=thread["project_path"], title=title)
    model = model_name(thread["model"], json.loads(thread["harness_state"] or "{}"))
    for m in db.execute("select seq, role, parts_json, metrics_json, ts from messages where thread_id = ? order by seq",
                        (thread["id"],)):
        if m["role"] == "user" and not out["prompt"]:
            out["prompt"] = prompt_text([p for p in json.loads(m["parts_json"]) if p.get("kind") == "text"])
        metrics = json.loads(m["metrics_json"] or "{}") or {}
        usage = metrics.get("usage")
        if m["role"] != "assistant" or not usage or metrics.get("usageIncomplete"):
            continue
        read = usage.get("cachedInputTokens") or 0  # Part of inputTokens. Reasoning is part of outputTokens.
        tokens = [(usage.get("inputTokens") or 0) - read, usage.get("outputTokens") or 0, read,
                  usage.get("cacheCreationInputTokens") or 0]
        cost = metrics.get("costUsd")
        out["rows"].append(row((thread["id"], m["seq"]), epoch(m["ts"]), maker(model or "", "freebuff"), model, tokens,
                               None if cost is None else [0, cost, 0, 0]))
    return out


READERS = [Reader("Codebuff", files, parse, beside=run_file), Reader("Freebuff Desktop", desktop_files, desktop_parse)]
