"""gptme. Format from agentsview and gptme's own source (MIT)."""
from pathlib import Path

from common import epoch, folder, json_lines

from .common import Reader, prompt_text, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens")


def files():
    return [f"{folder('GPTME_DIR', '~/.local/share/gptme/logs')}/*/conversation.jsonl"]


def parse(path):
    out, model = session([], id=Path(path).parent.name), ""
    for d in json_lines(path):
        if d.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(d.get("content"))
        if d.get("role") != "assistant":
            continue
        meta = d.get("metadata") or {}
        model = meta.get("model") or model
        u = meta.get("usage")
        if not u:
            continue
        tokens = [u.get(k) or 0 for k in FIELDS]
        # "openrouter/z-ai/glm@z-ai": the part after @ only picks the upstream host.
        at = model.rfind("@")
        provider, slash, name = (model[:at] if at > model.rfind("/") else model).partition("/")
        if not slash:
            provider, name = None, provider
        # Any other logged cost is gptme's own estimate.
        billed = meta.get("cost") if meta.get("cost_source") == "provider" else None
        # A time without a zone is local: gptme writes datetime.now(). agentsview reads it as UTC, which is wrong.
        # A forked conversation repeats the messages, with their times.
        out["rows"].append(row((d["timestamp"], *tokens), epoch(d["timestamp"]), provider, name, tokens,
                               None if billed is None else [0, billed, 0, 0]))
    return [out]


READERS = [Reader("gptme", files, parse)]
