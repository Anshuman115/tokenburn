"""Posit Assistant. Format from agentsview (MIT)."""
import json
from pathlib import Path

from common import folder, json_lines

from .common import Reader, prompt_text, row, session

FIELDS = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")


def files():
    return [f"{folder('POSIT_ASSISTANT_DIR', '~/.posit/assistant/workspaces')}/**/conversation.json"]


def beside(path):
    """The replies, the requests outside the conversation, and the workspace's own file."""
    here = Path(path).parent
    workspace = here.parent
    while workspace.name == "subagents":  # <workspace>/<conversation>/subagents/<conversation>
        workspace = workspace.parents[1]
    return [here / "lm-messages.jsonl", here / "usage-events.jsonl", workspace / "workspace.json"]


def split(u, model):
    tokens = [u.get(k) or 0 for k in FIELDS]
    # For these families "cache write" is really the rest of the uncached prompt.
    if model.lower().rpartition("/")[2].startswith(("glm-", "gemma-", "kimi-")):
        tokens[0] += tokens[3]
        tokens[3] = 0
    return tokens


def parse(path):
    here = Path(path).parent
    conversation = json.loads(Path(path).read_bytes())
    replies, events, workspace = beside(path)
    root = conversation.get("root") or {}
    started = root.get("timestamp") or 0
    times = {i: node["timestamp"] for node in conversation.get("messages") or [] for i in node.get("lmMessageIds") or []}
    out = session([], here.name, json.loads(workspace.read_bytes()).get("path") if workspace.exists() else None,
                  root.get("title") or "")
    # A changed message is written again, so the last one with an id is current.
    messages = {d["id"]: d["message"] for d in json_lines(replies) if d.get("message")} if replies.exists() else {}
    for i, message in messages.items():
        if message.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(message.get("content"))
        meta = ((message.get("providerOptions") or {}).get("providerMetadata") or {}).get("positai") or {}
        u = meta.get("usage")
        if message.get("role") != "assistant" or not u:
            continue
        model, stamp = meta.get("modelId") or "", meta.get("timestamp")
        tokens = split(u, model)
        # A forked conversation repeats messages with their times.
        out["rows"].append(row((stamp or (here.name, i), model, *tokens), (stamp or times.get(i, started)) / 1000,
                               meta.get("providerId"), model, tokens))
    # Cache keep-alive pings and classifier calls, which are not among the messages.
    for n, d in enumerate(json_lines(events) if events.exists() else ()):
        if d.get("type") == "usage" and d.get("kind"):
            model = d.get("modelId") or ""
            tokens = split(d, model)
            out["rows"].append(row((here.name, n, d.get("timestamp"), *tokens), (d.get("timestamp") or started) / 1000,
                                   d.get("providerId"), model, tokens))
    return [out]


READERS = [Reader("Posit Assistant", files, parse, beside)]
