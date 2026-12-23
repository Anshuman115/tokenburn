"""Shelley. Format from agentsview (MIT)."""
import json
from contextlib import closing

from common import database, folder, utc

from .common import Reader, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def files():
    return [f"{folder('SHELLEY_DIR', '~/.config/shelley')}/shelley.db"]


def parse(path):
    found = {}
    with closing(database(path)) as db:
        for m in db.execute("""SELECT c.conversation_id, c.slug, c.cwd, c.model, m.sequence_id, m.usage_data, m.created_at
                FROM conversations c JOIN messages m ON m.conversation_id = c.conversation_id
                WHERE json_valid(m.usage_data) ORDER BY c.conversation_id, m.sequence_id"""):
            u = json.loads(m["usage_data"])
            tokens = [u.get(k) or 0 for k in FIELDS]
            cost = u.get("cost_usd")  # The gateway's charge, 0 when it sent none.
            if any(tokens) or cost:  # User and tool messages carry an all-zero usage.
                key = m["conversation_id"]
                out = found.setdefault(key, session([], key, m["cwd"], m["slug"] or ""))
                out["rows"].append(row((key, m["sequence_id"]), utc(m["created_at"]), None, u.get("model") or m["model"],
                                       tokens, [0, cost, 0, 0] if cost else None))
    return list(found.values())


READERS = [Reader("Shelley", files, parse)]
