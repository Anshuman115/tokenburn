"""Unsloth Studio. Format from tokscale (MIT)."""
import json
from contextlib import closing

from common import columns, database, epoch, folder

from .common import Reader, row, session

PROVIDERS = {"gemini": "google", "kimi": "moonshotai", "local": "unsloth"}


def files():
    return [f"{folder('UNSLOTH_STUDIO_HOME', '~/.unsloth/studio')}/studio.db"]


def request(key, when, provider, model, u):
    prompt, output = u.get("promptTokens") or 0, u.get("completionTokens") or 0
    read = min(u.get("cachedTokens") or 0, prompt)  # The prompt includes both cache counts.
    write = min(u.get("cacheWriteTokens") or 0, prompt - read)
    total = max(u.get("totalTokens") or 0, prompt + output)
    return row(key, epoch(when), PROVIDERS.get(provider, provider), model,
               [total - output - read - write, output, read, write], [0, 0, 0, 0] if provider == "local" else None)


def parse(path):
    threads, api = {}, session([], "unsloth:api", title="Unsloth API")
    with closing(database(path)) as db:
        for r in db.execute("select m.id, m.thread_id, m.created_at, m.metadata_json, t.model_id from chat_messages m "
                            "left join chat_threads t on t.id = m.thread_id "
                            "where m.role = 'assistant' and json_valid(m.metadata_json)"):
            meta = json.loads(r["metadata_json"])
            u, reply = meta.get("contextUsage"), meta.get("responseDetails") or {}
            if u:
                out = threads.setdefault(r["thread_id"], session([], r["thread_id"]))
                out["rows"].append(request(("chat", r["id"]), r["created_at"], reply.get("providerType"),
                                           reply.get("responseModelId") or u.get("modelId") or r["model_id"], u))
        # Calls from other programs to the local API. Older versions have no such table.
        if columns(db, "api_usage_events"):
            for r in db.execute("select * from api_usage_events"):
                u = {"promptTokens": r["prompt_tokens"], "completionTokens": r["completion_tokens"],
                     "totalTokens": r["total_tokens"]}
                api["rows"].append(request(("api", r["id"]), r["created_at"], "local", r["model"], u))
    found = [*threads.values(), api]
    for out in found:
        out["rows"] = [r for r in out["rows"] if any(r[6])]
    return found


READERS = [Reader("Unsloth", files, parse)]
