"""Hermes Agent. Format from agentsview, tokscale and ccusage (MIT)."""
import glob
import os
from contextlib import closing

from common import HOME, clean, columns, database, epoch, maker, setting

from .common import Reader, row, session

# input leaves cache out, and reasoning is already part of output.
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
LEDGER_KEY = ("session_id", "model", "billing_provider", "billing_base_url", "billing_mode", "task")


def files():
    if own := setting("HERMES_HOME"):
        roots = [own]
    else:
        roots = [HOME / ".hermes"]
        if os.name == "nt":
            roots.append(f"{os.environ.get('LOCALAPPDATA') or HOME / 'AppData/Local'}/hermes")
    return [f"{glob.escape(str(root))}/{p}" for root in roots for p in ("state.db", "profiles/*/state.db")]


def tokens_of(record):
    return [record.get(name) or 0 for name in TOKENS]


def cost_of(record):
    """Dollars. 0 means that Hermes had no price, or that a subscription paid."""
    return record.get("actual_cost_usd") or record.get("estimated_cost_usd") or 0


def request(key, when, record, tokens, cost):
    model, provider = record.get("model") or "", record.get("billing_provider")
    if provider in (None, "", "unknown"):
        provider = maker(model)
    return row(key, epoch(when), provider, model, tokens, [0, cost, 0, 0] if cost > 0 else None)


def parse(path):
    """Older versions and forks lack the per-model table or some of its columns."""
    with closing(database(path)) as db:
        sessions = [dict(s) for s in db.execute("SELECT * FROM sessions")]
        ledger = {}
        if columns(db, "session_model_usage"):
            for entry in db.execute("SELECT * FROM session_model_usage"):
                ledger.setdefault(entry["session_id"], []).append(dict(entry))
    out = []
    for s in sessions:
        entries = ledger.get(s["id"], [])
        rows = [request(tuple(e.get(name) for name in LEDGER_KEY), e.get("first_seen") or s["started_at"], e,
                        tokens_of(e), cost_of(e)) for e in entries]
        # The session's own totals leave out auxiliary tasks such as titles and compression.
        counted = [e for e in entries if e.get("task") in (None, "", "voice_chat")]
        rest = [max(total - sum(column), 0) for total, *column in zip(tokens_of(s), *map(tokens_of, counted))]
        cost = round(cost_of(s) - sum(map(cost_of, counted)), 9)
        # An entry without a cost is priced from the price list, so its share of the total would count twice.
        if any(any(tokens_of(e)) and not cost_of(e) for e in counted):
            cost = 0
        rows.append(request((s["id"], "rest"), s["started_at"], s, rest, cost))
        rows = [r for r in rows if any(r[6]) or r[7]]
        if rows:
            out.append(session(rows, id=s["id"], cwd=s.get("cwd"), title=clean(s.get("title"))))
    return out


READERS = [Reader("Hermes Agent", files, parse)]
