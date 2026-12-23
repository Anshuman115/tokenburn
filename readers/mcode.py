"""MiniMax Code (mcode) runtime history. Format from tokscale (MIT)."""
import json
from pathlib import Path

from common import HOME, epoch, json_lines

from .common import Reader, row, session

FIELDS = ("input", "output", "cacheRead", "cacheWrite")


def files():
    sessions = f"{HOME}/.minimax/v2/sessions/*/*/*/*-session_*"
    # Compaction moves older turns to snapshots/. A snapshot.json is the older layout, for sessions without messages.jsonl.
    return [f"{sessions}/messages.jsonl", f"{sessions}/snapshots/*.jsonl", f"{sessions}/snapshot.json"]


def beside(path):
    return [Path(path).with_name("messages.jsonl")] if path.endswith("snapshot.json") else []


def legacy(path):
    """(message id, message). These messages can lack an id, but their order never changes."""
    for place, m in enumerate(json.loads(path.read_bytes()).get("piHistory") or []):
        yield m.get("msg_id") or m.get("id") or m.get("messageId") or m.get("responseId") or place, m


def parse(path):
    path = Path(path)
    if path.name == "snapshot.json":
        if path.with_name("messages.jsonl").exists():
            return []
        calls = legacy(path)
    else:
        calls = ((d.get("message_id"), d.get("message") or {}) for d in json_lines(path))
    folder = path.parents[1] if path.parent.name == "snapshots" else path.parent
    sid = folder.name.partition("-session_")[2]  # The folder is <time>-session_<id>.
    out = session([], sid)
    for mid, m in calls:
        u = m.get("usage") or {}
        tokens = [u.get(k) or 0 for k in FIELDS]
        if m.get("role") == "assistant" and any(tokens):
            # A fork copies messages with their "msg-" ids. Any other id is only a number within its session.
            # The logged cost is a placeholder, always 0.
            key = (mid, m["timestamp"]) if str(mid).startswith("msg-") else (sid, mid, m["timestamp"])
            out["rows"].append(row(key, epoch(m["timestamp"]), m.get("provider"), m.get("model"), tokens))
    return [out]


READERS = [Reader("MiniMax Code", files, parse, beside)]
