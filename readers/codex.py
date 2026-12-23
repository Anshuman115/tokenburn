"""Codex CLI and app."""
import json

from common import epoch, folder
from .common import Reader, prompt_text, session

try:
    from compression import zstd  # Python 3.14. Older versions skip the logs Codex has compressed.
except ImportError:
    zstd = None

NAME = "Codex"


def files():
    root = folder("CODEX_HOME", "~/.codex")
    return [f"{root}/{d}/**/*.jsonl{z}" for d in ("sessions", "archived_sessions") for z in ("", ".zst") if zstd or not z]


def codex_parent(meta):
    """The thread this one was forked from or started by."""
    source = meta.get("source")
    subagent = source.get("subagent") if isinstance(source, dict) else None
    spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
    return meta.get("forked_from_id") or meta.get("parent_thread_id") or (spawn or {}).get("parent_thread_id")


def parse(path):
    out = session([], thread=None, parent=None)
    model, previous, speed = "unknown", None, 1
    responses, compactions, counted = {}, [], set()

    def add(key, pos, when, u, model, speed):
        read, write = u.get("cached_input_tokens", 0), u.get("cache_write_input_tokens", 0)
        out["rows"].append((key, pos, when, "openai-codex", model, None,
                            [max(u["input_tokens"] - read - write, 0), u["output_tokens"], read, write], None, 0, speed))

    opener = zstd.open if path.endswith(".zst") else open
    with opener(path, "rb") as fh:
        for pos, line in enumerate(fh):
            if not any(k in line for k in (b'"session_meta"', b'"turn_context"', b'"token_count"', b'"role":"user"',
                                           b'"token_usage_record"', b'"compacted"', b'"thread_settings_applied"')):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p, kind = d.get("payload") or {}, d.get("type")
            if kind == "session_meta":
                out["cwd"] = out["cwd"] or p.get("cwd")
                out["account"] = out["account"] or p.get("creator_account_id")
                if not out["thread"]:  # Later ones are the parent's, copied into this log.
                    out["thread"], out["parent"] = p.get("id"), codex_parent(p)
            elif kind == "turn_context":
                model = p.get("model") or model
            elif kind == "token_usage_record":
                responses[p.get("response_id")] = pos, epoch(d["timestamp"]), p["usage"], model, speed
            elif kind == "compacted":
                compactions.append(p.get("compaction_response_id"))
            elif p.get("type") == "thread_settings_applied":
                # OpenAI's priority tier costs twice the standard price.
                speed = 2 if (p.get("thread_settings") or {}).get("service_tier") == "priority" else 1
            elif p.get("role") == "user":
                out["prompt"] = out["prompt"] or prompt_text(p.get("content"))
            elif p.get("type") == "token_count":
                info = p.get("info") or {}
                total, u = info.get("total_token_usage"), info.get("last_token_usage")
                if not total or not u or total == previous:  # Codex repeats the last count on quota updates.
                    continue
                previous = total
                counted.add((u["input_tokens"], u["output_tokens"]))
                # Subagents replay the parent's counts under new timestamps, so the counts themselves are the key.
                add((*sorted(total.items()), *sorted(u.items())), pos, epoch(d["timestamp"]), u, model, speed)
    # Summarising a long thread is a request too, but Codex often logs no count for it.
    for response in set(compactions) & responses.keys():
        pos, when, u, model, speed = responses[response]
        if (u["input_tokens"], u["output_tokens"]) not in counted:
            add(response, pos, when, u, model, speed)
    return [out]


READERS = [Reader(NAME, files, parse)]
