"""Qoder and Qoder CN. Format from tokscale (MIT).

Qoder hides the counts of its own managed models unless the user turns them on. Those requests are missing here, because
nothing is estimated from text."""
import os
from pathlib import Path

from common import epoch, folder, json_lines, maker

from .common import Reader, prompt_text, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def files():
    roots = folder("QODER_CONFIG_DIR", "~/.qoder"), folder("QODERCN_CONFIG_DIR", "~/.qoder-cn")
    return [f"{root}/projects/**/*.jsonl" for root in roots]


def parse(path):
    name = Path(path).name
    if name.endswith(".checkpoints.jsonl") or (name == "journal.jsonl" and "subagents" in Path(path).parts):
        return []  # Copies, not session logs.
    out, chosen = session([]), None
    for pos, d in enumerate(json_lines(path)):
        kind, m = d.get("type"), d.get("message") or {}
        out["id"] = out["id"] or d.get("sessionId")
        out["cwd"] = out["cwd"] or d.get("cwd")
        # A reply can name its model only as "auto". The real one is on the question before it, or in the settings.
        named = d.get("businessModelKey") or (d.get("model") if kind == "runtime-config" else m.get("model"))
        if named not in (None, "auto", "<synthetic>"):
            chosen = named
        if kind == "user":
            out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
        u = m.get("usage")
        if kind != "assistant" or not u or d.get("isApiErrorMessage") or m.get("model") == "<synthetic>":
            continue
        tokens = [u.get(k) or 0 for k in FIELDS]
        # Qoder's own servers, which also report how full the context is, count the cache reads in the input.
        if "context_usage_ratio" in u and tokens[2] <= tokens[0]:
            tokens[0] -= tokens[2]
        if any(tokens):
            model = chosen or "auto"
            hourly = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            # A reply is written several times while it grows, with one message id. The largest copy counts.
            out["rows"].append(row(m.get("id") or d.get("requestId") or d.get("uuid") or (path, pos),
                                   epoch(d.get("timestamp")) or os.path.getmtime(path), maker(model, "qoder"), model, tokens,
                                   hour_writes=min(hourly, tokens[3]), pos=pos))
    return [out]


READERS = [Reader("Qoder", files, parse)]
