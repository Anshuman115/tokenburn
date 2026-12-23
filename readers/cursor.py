"""Cursor IDE. Format from codeburn (MIT)."""
import glob
import re
from contextlib import closing

from common import app_support, database, epoch, maker

from .common import Reader, prompt_text, row, session

COMPOSER = re.compile(r"bubbleId:([0-9a-fA-F-]{36}):")
# Cursor writes "claude-4.5-sonnet-thinking" for what the price list calls "claude-sonnet-4-5".
CLAUDE = re.compile(r"claude-(\d+)(?:\.(\d+))?-(sonnet|opus|haiku).*")


def files():
    return [f"{glob.escape(str(app_support('Cursor')))}/User/globalStorage/state.vscdb"]


def model_name(raw):
    if not raw or raw == "default":
        return "cursor-auto"
    return CLAUDE.sub(lambda m: "-".join(filter(None, ("claude", m[3], m[1], m[2]))), raw)


def parse(path):
    with closing(database(path)) as db:
        bubbles = db.execute("""
            select key, json_extract(v, '$.bubbleId') as bubble, json_extract(v, '$.type') as type,
                   json_extract(v, '$.createdAt') as created,
                   json_extract(v, '$.tokenCount.inputTokens') as made_in,
                   json_extract(v, '$.tokenCount.outputTokens') as made_out,
                   json_extract(v, '$.modelInfo.modelName') as model,
                   case json_extract(v, '$.type') when 1 then substr(json_extract(v, '$.text'), 1, 500) end as text
            from (select key, cast(value as text) as v from cursorDiskKV
                  where key >= 'bubbleId:' and key < 'bubbleId;')
            where json_valid(v)""").fetchall()
    chats = {}
    for b in bubbles:
        found = COMPOSER.match(b["key"])
        if found and b["created"]:
            chats.setdefault(found[1], []).append((epoch(b["created"]), b))
    out = []
    for composer, chat in chats.items():
        chat.sort(key=lambda pair: pair[0])
        # A user bubble names no model, so it takes the conversation's.
        fallback = next((b["model"] for _, b in chat if b["model"]), None)
        one = session([], id=composer)
        for pos, (when, b) in enumerate(chat):
            one["prompt"] = one["prompt"] or prompt_text(b["text"] or "")
            tokens = [b["made_in"] or 0, b["made_out"] or 0, 0, 0]
            # Current builds often log zeros. Those requests are unknown, so they are not counted.
            if not any(tokens):
                continue
            model = model_name(b["model"] or fallback)
            # A forked chat copies its bubbles, so the bubble's own id is the key.
            one["rows"].append(row(b["bubble"] or b["key"], when, maker(model, "cursor"), model, tokens, pos=pos))
        out.append(one)
    return out


READERS = [Reader("Cursor", files, parse)]
