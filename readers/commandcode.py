"""Command Code. Format from agentsview, tokscale and codeburn (MIT)."""
from pathlib import Path

from common import epoch, folder, json_lines, maker

from .common import Reader, prompt_text, row, session


def files():
    return [f"{folder('COMMANDCODE_PROJECTS_DIR', '~/.commandcode/projects')}/*/*.jsonl"]


def parse(path):
    """A rewound branch stays in the log and is counted, since it was paid for."""
    if "." in Path(path).stem:  # A second dot marks a side file, such as <id>.checkpoints.jsonl.
        return []
    out = session([], id=Path(path).stem)
    for d in json_lines(path):
        if d.get("type") == "session":
            out["cwd"] = d.get("cwd")
        message, u = d.get("message") or {}, d.get("usage") or {}
        if message.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(message.get("content"))
        # inputTokens is the whole prompt, cache included. outputTokens includes reasoning.
        read, write = u.get("cacheReadTokens") or 0, u.get("cacheWriteTokens") or 0
        tokens = [max((u.get("inputTokens") or 0) - read - write, 0), u.get("outputTokens") or 0, read, write]
        cost = u.get("costUsd")  # What Command Code charged. 0 for its free models.
        if not (any(tokens) or cost) or not d.get("timestamp"):
            continue
        model = (d.get("model") or "").rsplit("/", 1)[-1].lower()
        # A fork copies entries into a new file. messageId is unique. The short id is only unique with its time.
        key = (message.get("meta") or {}).get("messageId") or (d.get("id"), d["timestamp"])
        out["rows"].append(row(key, epoch(d["timestamp"]), maker(model, "commandcode"), model, tokens,
                               None if cost is None else [0, cost, 0, 0],
                               hour_writes=min(u.get("cacheWriteTokens1h") or 0, write)))
    return [out]


READERS = [Reader("Command Code", files, parse)]
