"""Raven telemetry. Format from tokscale (MIT)."""
from common import epoch, folder, json_lines, maker

from .common import Reader, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def files():
    return [f"{folder('RAVEN_HOME', '~/.raven')}/telemetry/usage-????-??-??.jsonl"]


def parse(path):
    sessions = {}
    for pos, d in enumerate(json_lines(path)):
        if "_type" in d or d.get("schema_version") not in (None, 2):
            continue
        root, sid = d.get("root_session_key"), d.get("session_key") or "unknown"
        # A delegated call is logged again for the subagent, without a finish reason.
        if root and d.get("finish_reason") is None and sid.startswith(f"{root}:subagent:"):
            continue
        tokens = [d.get(k) or 0 for k in FIELDS]  # They do not overlap, and the output includes reasoning.
        # Lines without a version hold only Raven's own estimate.
        cost = d.get("cost_usd") if d.get("schema_version") else None
        if any(tokens) or cost:
            model = d.get("model") or "unknown"
            # Equal lines are separate requests, so the place in the file is the key.
            sessions.setdefault(sid, session([], sid))["rows"].append(row(
                (path, pos), epoch(d["ts"]), maker(model), model, tokens, None if cost is None else [0, cost, 0, 0], pos=pos))
    return list(sessions.values())


READERS = [Reader("Raven", files, parse)]
