"""JetBrains Junie CLI. Format from agentsview and tokscale (MIT)."""
import json
import os
from pathlib import Path

from common import HOME, clean, epoch, json_lines, maker

from .common import Reader, prompt_text, row, session

FIELDS = ("inputTokens", "outputTokens", "cacheInputTokens", "cacheCreateTokens")


def files():
    return [f"{HOME}/.junie/sessions/*/events.jsonl"]


def beside(path):
    return [Path(path).parents[1] / "index.jsonl"]


def parse(path):
    sid = Path(path).parent.name
    out = session([], sid)
    [index] = beside(path)
    for listed in json_lines(index) if index.exists() else ():
        if listed.get("sessionId") == sid:  # Junie adds a line for every change. The last one is current.
            out["cwd"], out["title"] = listed.get("projectDir"), clean(listed.get("taskName"))
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            if not any(k in line for k in (b"LlmResponseMetadataEvent", b"UserPromptEvent", b"SessionTitleSetEvent")):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("kind") == "UserPromptEvent":  # "prompt" also holds the context Junie adds.
                out["prompt"] = out["prompt"] or prompt_text(d.get("presentablePrompt") or d.get("prompt"))
            elif d.get("kind") == "SessionTitleSetEvent":
                out["title"] = clean(d.get("name")) or out["title"]
            reply = (d.get("event") or {}).get("agentEvent") or {}
            # Other kinds of event, such as AgentStateUpdatedEvent, repeat the usage of the reply they describe.
            if d.get("kind") != "SessionA2uxEvent" or reply.get("kind") != "LlmResponseMetadataEvent":
                continue
            when = epoch(d.get("timestampMs")) or os.path.getmtime(path)
            for i, u in enumerate(reply.get("modelUsage") or []):
                model, cost, tokens = u["model"], u.get("cost"), [u.get(k) or 0 for k in FIELDS]
                if any(tokens) or cost:
                    out["rows"].append(row((sid, d.get("timestampMs") or pos, model, *tokens, i), when,
                                           u.get("provider") or maker(model), model, tokens,
                                           None if cost is None else [0, cost, 0, 0], pos=pos))
    return [out]


READERS = [Reader("Junie", files, parse, beside)]
