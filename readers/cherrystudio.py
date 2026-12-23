"""Cherry Studio, its agent transcripts and its chat database. Format from tokscale (MIT)."""
import os
from contextlib import closing

from common import app_support, columns, database, epoch, json_lines, maker

from .common import Reader, prompt_text, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def files():
    root = app_support("CherryStudio")
    return [f"{root}/.claude/projects/**/*.jsonl", f"{root}/Data/Agents/.claude/projects/**/*.jsonl",
            f"{root}/Data/cherrystudio.sqlite"]


def transcript(path):
    out, replies, requests = session([]), [], {}
    for pos, d in enumerate(json_lines(path)):
        m = d.get("message") or {}
        out["cwd"] = out["cwd"] or d.get("cwd")
        if d.get("type") == "user":
            out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
        if d.get("type") == "assistant" and m.get("usage") and m.get("model") not in (None, "<synthetic>"):
            replies.append((pos, d, m))
            if d.get("requestId"):
                requests.setdefault(m.get("id"), d["requestId"])
    for pos, d, m in replies:
        u, tokens = m["usage"], [m["usage"].get(k) or 0 for k in FIELDS]
        if not any(tokens):
            continue
        # A reply is written several times while it grows, and the largest copy counts. The request id names it best, but
        # the first copies can have only the message id.
        key = d.get("requestId") or requests.get(m.get("id")) or m.get("id") or d.get("uuid") or (path, pos)
        hourly = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
        out["rows"].append(row(key, epoch(d.get("timestamp")) or os.path.getmtime(path), maker(m["model"]), m["model"],
                               tokens, hour_writes=min(hourly, tokens[3]), pos=pos))
    return out


def chats(path):
    out = session([], title="Cherry Studio chat")
    with closing(database(path)) as db:
        # Older versions have no such table.
        exists = columns(db, "ai_usage_record")
        for r in map(dict, db.execute("select * from ai_usage_record") if exists else ()):
            # Agent requests are in the transcripts already.
            if r.get("record_kind", "invocation") != "invocation" or r.get("message_kind") not in (None, "chat"):
                continue
            read = r.get("cache_read_tokens") or 0
            write = r.get("cache_write_tokens") or r.get("cache_creation_tokens") or 0  # The older name.
            fresh = r.get("no_cache_tokens")
            if fresh is None:  # The input includes the cache.
                fresh = max((r.get("input_tokens") or 0) - read - write, 0)
            tokens, cost, model = [fresh, r.get("output_tokens") or 0, read, write], r.get("cost"), r.get("model_id") or "unknown"
            if cost and str(r.get("cost_currency")).upper() != "USD":
                cost = None
            if any(tokens) or cost:
                out["rows"].append(row(("chat", r["id"]), epoch(r["created_at"]), r.get("provider_id") or maker(model), model,
                                       tokens, None if cost is None else [0, cost, 0, 0]))
    return out


def parse(path):
    return [chats(path) if path.endswith(".sqlite") else transcript(path)]


READERS = [Reader("Cherry Studio", files, parse)]
