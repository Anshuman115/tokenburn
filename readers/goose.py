"""Goose. Format from codeburn, agentsview and tokscale (MIT)."""
import glob
import json
import os
from contextlib import closing

from common import HOME, clean, columns, database, epoch, folder, setting, utc

from .common import Reader, row, session

COUNTS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "total_tokens")
# With these providers Goose runs another tool, which keeps its own log of the same requests. cursor-agent and amp-acp also
# run one, but Cursor's logs no tokens and Amp keeps its threads on a server, so Goose has the only count.
LOGGED_ELSEWHERE = {"claude-code", "claude-acp", "codex", "codex-acp", "gemini-cli", "copilot-acp", "pi-acp"}


def files():
    if own := setting("GOOSE_PATH_ROOT"):
        roots = [f"{own}/data/sessions"]
    else:
        roots = [folder("XDG_DATA_HOME", "~/.local/share") / "goose/sessions",
                 HOME / "Library/Application Support/goose/sessions", HOME / ".local/share/Block/goose/sessions"]
        if os.name == "nt":
            roots.append(f"{os.environ.get('APPDATA') or HOME / 'AppData/Roaming'}/Block/goose/data/sessions")
    return [f"{glob.escape(str(root))}/sessions.db" for root in roots]


def request(key, when, provider, model, counts, cost):
    """Cache reads and writes are part of the input. A total above input + output is output that was not counted."""
    used, output, read, write, total = counts
    tokens = [max(used - read - write, 0), output + max(total - used - output, 0), read, write]
    # Goose leaves the cost empty when it has no price, so a 0 is a real price.
    return row(key, when, provider, model, tokens, None if cost is None else [0, cost, 0, 0])


def unlogged(s, entries):
    """What the session totals hold beyond the ledger: the token counts and the cost."""
    counts = []
    for name in COUNTS:
        total = s.get(f"accumulated_{name}")
        if total is None:  # Older sessions have only the plain column. A 0 is a real total.
            total = s.get(name) or 0
        counts.append(max(total - sum(e[name] or 0 for e in entries), 0))
    cost = s.get("accumulated_cost")
    if entries and cost is not None:
        # An entry without a cost is priced from the price list, so its share of the total would count twice.
        cost -= sum(e["cost"] or 0 for e in entries)
        if cost < 1e-9 or any(e["cost"] is None for e in entries):
            cost = None
    return counts, cost


def parse(path):
    """Goose 1.42 and later log each request in usage_ledger. Before that there are only session totals."""
    out = []
    with closing(database(path)) as db:
        ledger = {}
        if columns(db, "usage_ledger"):
            for entry in db.execute("SELECT * FROM usage_ledger"):
                ledger.setdefault(entry["session_id"], []).append(entry)
        for s in map(dict, db.execute("SELECT * FROM sessions WHERE model_config_json != ''")):
            if s["provider_name"] in LOGGED_ELSEWHERE:
                continue
            model = json.loads(s["model_config_json"]).get("model_name")
            provider = (s["provider_name"] or "").replace("_", "-")
            started, entries = utc(s["created_at"]), ledger.get(s["id"], [])
            key = s["id"], s["created_at"]  # Ids such as 20260901_1 repeat across databases.
            rows = []
            for e in entries:
                # Totals carried over from before the ledger have no date of their own.
                when = started if e["cost_source"] == "carried_forward" else epoch(e["created_timestamp"])
                rows.append(request((*key, e["id"]), when, provider, e["model"] or model,
                                    [e[name] or 0 for name in COUNTS], e["cost"]))
            rows.append(request(key, started, provider, model, *unlogged(s, entries)))
            rows = [r for r in rows if any(r[6])]
            if rows:
                out.append(session(rows, id=s["id"], cwd=s.get("working_dir"), title=clean(s.get("name"))))
    return out


READERS = [Reader("Goose", files, parse)]
