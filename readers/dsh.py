"""DeepSeek Harness (DSH). Format from codeburn and tokscale (MIT)."""
import json
import re
from pathlib import Path

from common import clean, epoch, folder

from .codex import zstd  # DSH compresses its logs unless told not to.
from .common import Reader, prompt_text, row, session

LOG = re.compile(r"session(?:\.v(\d+))?\.jsonl(\.zstd)?")
PROVIDERS = {"claude": "anthropic", "codex": "openai-codex"}  # DSH's names for signing in with those tools' plans.
FIELDS = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")


def files():
    root = folder("DSH_HOME", "~/.dsh")
    return [f"{root}/sessions/*/*/session*.jsonl{z}" for z in ("", ".zstd") if zstd or not z]


def generation(path):
    """A migrated session keeps its older logs beside the new one. The highest version holds the whole history."""
    name = LOG.fullmatch(path.name)
    return (int(name[1] or 0), bool(name[2])) if name else (-1, False)


def generations(path):
    return list(Path(path).parent.glob("session*.jsonl*"))


def events(path):
    with (zstd.open if path.endswith(".zstd") else open)(path, "rb") as fh:
        try:
            for line in fh:
                try:
                    yield json.loads(line)
                except ValueError:  # A line still being written.
                    continue
        except EOFError:  # So is the last compressed frame of a live session.
            return


def usage_of(kind, data):
    """The counts of a reply. One that was cut off has them only in its saved stream."""
    chunks = [data] if kind == "assistant/chunk" else data.get("stream") or []
    streamed = [chunk["usage"] for part in chunks if (chunk := part.get("chunk") or {}).get("usage")]
    return data.get("usage") or (streamed[-1] if streamed else None)


def parse(path):
    if generation(Path(path)) < max(map(generation, generations(path))):
        return []
    out = session([], Path(path).parent.name)
    log, inherited = list(events(path)), -1
    # A fork starts with a copy of its parent's events. The marker for where the copy ends comes after it.
    for d in log:
        if d.get("type") == "session":
            out["id"], out["cwd"] = d.get("id") or out["id"], d.get("cwd")
            inherited = max(inherited, (d.get("seedLength") or 0) - 1)
        elif d.get("type") == "session/end-seed" and (d.get("data") or {}).get("inherited"):
            inherited = max(inherited, d["seq"])
    calls, retries, current = {}, {}, {}
    for pos, d in enumerate(log):
        kind, data = d.get("type"), d.get("data") or {}
        slot = data.get("turn"), data.get("step")
        if kind == "request/header":
            current = (data.get("header") or {}).get("config") or current
        elif kind == "request/context":
            current = current | {k: data[k] for k in ("provider", "model") if data.get(k)}
        elif kind == "session/title":
            out["title"] = clean(data.get("title")) or out["title"]
        if d.get("seq", inherited + 1) <= inherited:
            continue
        if kind == "user/message" and (data.get("source") or {}).get("kind") == "user":
            out["prompt"] = out["prompt"] or prompt_text(data.get("content"))
        elif kind == "llm/retry-started":
            retries[slot] = retries.get(slot, 0) + 1
        elif kind in ("assistant/chunk", "assistant/message", "assistant/attempt", "compaction/summary"):
            u = usage_of(kind, data)
            if not u:
                continue
            # One request is reported while it streams and again when it ends. Only a retry is a new request.
            step = kind != "compaction/summary" and slot[1] is not None
            key = (*slot, retries.get(slot, 0)) if step else ("seq", d.get("seq", pos))
            if kind == "assistant/chunk" and key in calls and calls[key][0]:
                continue
            source = (data.get("message") or {}).get("source") or {}
            served = ((source.get("replayState") or {}).get("response") or {}).get("responseModel")
            provider = source.get("provider") or current.get("provider")
            tokens = [u.get(k) or 0 for k in FIELDS]  # Output already includes the reasoning tokens.
            calls[key] = kind != "assistant/chunk", row(
                (out["id"], *key), epoch(d["time"]), PROVIDERS.get(provider, provider),
                served or source.get("model") or current.get("model"), tokens, pos=pos)
    out["rows"] = [found for _, found in calls.values() if any(found[6])]
    return [out]


READERS = [Reader("DeepSeek Harness", files, parse, generations)]
