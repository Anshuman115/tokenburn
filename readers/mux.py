"""Mux. Format from codeburn (MIT)."""
import glob
import json
from pathlib import Path

from common import epoch, folder, json_lines

from .common import Reader, prompt_text, row, session


def files():
    root = glob.escape(str(folder("MUX_ROOT", "~/.mux")))
    # session-usage.json holds the same requests as totals, so only the chats are read.
    return [f"{root}/sessions/*/{p}chat.jsonl" for p in ("", "subagent-transcripts/*/")]


def workspace_of(path):
    """A subagent's chat lies inside its parent workspace."""
    folders = Path(path).parents
    return folders[2] if folders[1].name == "subagent-transcripts" else folders[0]


def config_of(path):
    """The file that says which project a workspace belongs to."""
    return workspace_of(path).parent.parent / "config.json"


def project_of(path):
    try:
        projects = json.loads(config_of(path).read_text("utf-8")).get("projects") or []
    except FileNotFoundError:
        return None
    name = workspace_of(path).name
    return next((project for project, info in projects
                 if any(w.get("id") == name for w in info.get("workspaces") or [])), None)


def parse(path):
    out = session([], id=workspace_of(path).name, cwd=project_of(path))
    for pos, m in enumerate(json_lines(path)):
        if m.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(m.get("parts"))
            continue
        meta = m.get("metadata") or {}
        u, when = meta.get("usage"), epoch(meta.get("timestamp") or m.get("createdAt"))
        if m.get("role") != "assistant" or not u or not when:
            continue
        read = u.get("cachedInputTokens") or 0
        write = ((meta.get("providerMetadata") or {}).get("anthropic") or {}).get("cacheCreationInputTokens") or 0
        # inputTokens includes both cache counts. outputTokens includes reasoning, except in some Gemini records, which
        # show more reasoning than output.
        output = max(u.get("outputTokens") or 0, u.get("reasoningTokens") or 0)
        tokens = [max((u.get("inputTokens") or 0) - read - write, 0), output, read, write]
        if any(tokens):
            provider, _, model = (meta.get("model") or "").rpartition(":")
            # A forked workspace copies the chat, so the workspace is not part of the key.
            out["rows"].append(row((m.get("id") or pos, when), when, provider, model, tokens, pos=pos))
    return [out]


READERS = [Reader("Mux", files, parse, lambda path: [config_of(path)])]
