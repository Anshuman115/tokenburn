"""Open Code Review. Format from agentsview and tokscale (MIT)."""
import os

from common import epoch, folder, json_lines

from .common import Reader, row, session


def files():
    return [f"{folder('OPENCODEREVIEW_DIR', '~/.opencodereview/sessions')}/*/*.jsonl"]


def parse(path):
    out, model = session([]), None
    for pos, d in enumerate(json_lines(path)):
        if d.get("type") == "session_start":
            out["id"], out["cwd"], model = d.get("sessionId"), d.get("cwd"), d.get("model")
        u = d.get("usage")
        if d.get("type") != "llm_response" or not u:
            continue
        read, write = u.get("cache_read_tokens") or 0, u.get("cache_write_tokens") or 0
        # prompt_tokens includes the cache reads and writes, as in agentsview's fixture. tokscale treats them as separate.
        tokens = [max((u.get("prompt_tokens") or 0) - read - write, 0), u.get("completion_tokens") or 0, read, write]
        # A write that is tried again repeats the line. Not every version gives it an id.
        stamp = d.get("timestamp")
        key = d.get("uuid") or ((out["id"], stamp, *tokens) if stamp else (path, pos))
        out["rows"].append(row(key, epoch(stamp) or os.path.getmtime(path), None, d.get("model") or model, tokens, pos=pos))
    return [out]


READERS = [Reader("Open Code Review", files, parse)]
