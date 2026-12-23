"""Aside browser agent. Format from tokscale (MIT)."""
import json
from contextlib import closing
from pathlib import Path

from common import HOME, columns, database, epoch, json_lines, maker

from .common import Reader, prompt_text, row, session
from .pi import PARTS

ROUTES = ("ai-gateway", "aside", "unknown")  # These say how the request went, not who served the model.


def files():
    account = f"{HOME}/.aside/u/*"
    return [f"{account}/sessions/*/messages.jsonl", f"{account}/bayside.sqlite"]


def add(out, m, when, pos):
    if m.get("role") == "user":
        out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
    u = m.get("usage")
    if m.get("role") != "assistant" or not u:
        return
    tokens = [u.get(k) or 0 for k in PARTS]
    cost = (u.get("cost") or {}).get("total")  # Aside logs 0 when it does not know the price.
    if not any(tokens) and not cost:
        return
    model, provider = m.get("model") or "unknown", m.get("provider")
    if provider == "claude-code":
        provider = "anthropic"
    elif provider in (None, *ROUTES):
        provider = maker(model)
    # The same reply is in the log and in the database.
    key = (provider, m["responseId"]) if m.get("responseId") else (out["id"], pos)
    out["rows"].append(row(key, epoch(m.get("timestamp")) or when, provider, model, tokens,
                           [0, cost, 0, 0] if cost else None, hour_writes=min(u.get("cacheWrite1h") or 0, tokens[3]), pos=pos))


def read_database(path):
    sessions = {}
    with closing(database(path)) as db:
        # A new account has no such table yet.
        if not columns(db, "bayside_events"):
            return []
        for r in db.execute("select session, seq, at, body from bayside_events where kind = 'message' and json_valid(body) "
                            "order by session, seq"):
            sid, d = f"{path.parent.name}/{r['session']}", json.loads(r["body"])
            add(sessions.setdefault(sid, session([], sid)), d.get("message") or d, epoch(r["at"]), r["seq"])
    return list(sessions.values())


def parse(path):
    path = Path(path)
    if path.name == "bayside.sqlite":
        return read_database(path)
    out = session([], f"{path.parents[2].name}/{path.parent.name}")
    for pos, m in enumerate(json_lines(path)):
        add(out, m, path.stat().st_mtime, pos)
    return [out]


READERS = [Reader("Aside", files, parse)]
