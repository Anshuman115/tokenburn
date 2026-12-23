"""bb (get-bb/bb). Format from tokscale (MIT)."""
import json
from contextlib import closing

from common import HOME, clean, columns, database, epoch, folder, maker

from .common import Reader, row, session

FIELDS = ("inputTokens", "outputTokens", "cachedInputTokens", "cacheReadInputTokens", "cacheWriteInputTokens",
          "reasoningOutputTokens", "totalTokens")


def files():
    return [f"{folder('BB_DATA_DIR', '~/.bb')}/bb.db", f"{HOME}/.bb-dev/*/bb.db"]


def split(u):
    """[fresh input, output, cache read, cache write] from either an inclusive or an exclusive report."""
    fresh, output, cached, read, write, reasoning, total = (u.get(k) for k in FIELDS)
    fresh, output, reasoning, write = fresh or 0, output or 0, reasoning or 0, write or 0
    read = (cached if read is None else read) or 0
    if total == fresh + output and fresh >= read + write:
        fresh -= read + write
    # Reasoning is extra unless the total shows that the output already holds it.
    if output < reasoning or total != fresh + read + write + output:
        output += reasoning
    return [fresh, output, read, write]


def parse(path):
    sessions, fallback, totals = {}, {}, {}
    with closing(database(path)) as db:
        # Claude Code and Codex threads are in those tools' own logs, so they are counted there.
        threads = {t["id"]: t for t in db.execute(
            "select * from threads where provider_id not in ('claude-code', 'codex')")}
        defaults = {}
        if columns(db, "project_execution_defaults"):
            defaults = {(d["project_id"], d["provider_id"]): d["model"]
                        for d in db.execute("select * from project_execution_defaults")}
        for e in db.execute("select thread_id, turn_id, sequence, type, data, created_at from events "
                            "where type in ('thread/tokenUsage/updated', 'provider/modelFallback') "
                            "order by thread_id, sequence"):
            t = threads.get(e["thread_id"])
            if not t:
                continue
            try:
                data = json.loads(e["data"])
            except ValueError:
                continue
            tid = t["id"]
            if e["type"] == "provider/modelFallback":
                fallback[tid] = data.get("fallbackModel") or fallback.get(tid)
                continue
            usage = data.get("tokenUsage") or {}
            last, total = usage.get("last") or {}, usage.get("total") or {}
            previous = totals.get(tid, [0, 0, 0, 0])
            if total:
                totals[tid] = split(total)
            if any(last.values()):
                tokens = split(last)
            elif any(total.values()):
                tokens = [max(a - b, 0) for a, b in zip(totals[tid], previous)]
            else:
                continue
            if not any(tokens):
                continue
            model = fallback.get(tid) or t["model_override"] or defaults.get(
                (t["project_id"], t["provider_id"])) or "unknown"
            out = sessions.setdefault(tid, session([], tid, title=clean(t["title"])))
            hourly = (usage.get("promptCacheTtlMs") or 0) >= 3_600_000
            out["rows"].append(row((e["turn_id"] or e["created_at"], e["sequence"], *tokens[:2]), epoch(e["created_at"]),
                                   maker(model, t["provider_id"]), model, tokens, hour_writes=tokens[3] if hourly else 0,
                                   pos=e["sequence"]))
    return list(sessions.values())


READERS = [Reader("bb", files, parse)]
