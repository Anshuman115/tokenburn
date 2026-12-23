"""Open Design. Format from codeburn (MIT)."""
import glob
from pathlib import Path

from common import app_support, epoch, json_lines

from .common import Reader, row, session


def files():
    root = glob.escape(str(app_support("Open Design")))
    return [f"{root}/{p}/runs/*/events.jsonl" for p in ("namespaces/*/data", "data")]


def parse(path):
    run = Path(path).parent.name
    out = session([], id=run)
    model = None
    for pos, entry in enumerate(json_lines(path)):
        event, data = entry.get("event"), entry.get("data") or {}
        if event == "start" or (event == "agent" and data.get("type") == "status"):
            model = data.get("model") or model
        elif event == "agent" and data.get("type") == "usage" and entry.get("timestamp"):
            u = data.get("usage") or {}
            read = u.get("cached_read_tokens") or 0
            provider, _, name = (model or "").rpartition(":")
            if not provider and name.lower().startswith("glm"):
                provider = "zai"
            # input_tokens includes the cached ones, and output_tokens leaves thinking out.
            tokens = [max((u.get("input_tokens") or 0) - read, 0),
                      (u.get("output_tokens") or 0) + (u.get("thought_tokens") or 0), read, 0]
            out["rows"].append(row((run, entry.get("id") or pos), epoch(entry["timestamp"]), provider, name, tokens, pos=pos))
    return [out]


READERS = [Reader("Open Design", files, parse)]
