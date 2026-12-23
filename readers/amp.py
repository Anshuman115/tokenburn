"""Amp. Format from ccusage, tokscale and agentsview (MIT). Newer Amp keeps threads on its server, so only local ones show."""
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from common import clean, epoch, maker, setting

from .common import Reader, prompt_text, row, session

CREDIT_USD = 0.01  # Checked on real threads: the logged credits are the list price of the tokens in cents.


def files():
    roots = setting("AMP_DATA_DIR", "~/.local/share/amp").split(",")  # ccusage's setting, which takes several.
    return [f"{Path(r.strip()).expanduser()}/threads/*.json" for r in roots]


def parse(path):
    with open(path, encoding="utf-8") as fh:
        thread = json.load(fh)
    messages = thread.get("messages") or []
    trees = ((thread.get("env") or {}).get("initial") or {}).get("trees") or [{}]
    out = session([], id=thread["id"], cwd=unquote(urlsplit(trees[0].get("uri") or "").path),
                  title=clean(thread.get("title")))
    out["prompt"] = next(filter(None, (prompt_text(m.get("content")) for m in messages if m.get("role") == "user")), "")

    def add(key, when, record, tokens):
        if any(tokens):
            model, credits = record.get("model"), record.get("credits")
            out["rows"].append(row((thread["id"], key), epoch(when or thread["created"]), maker(model or "", "amp"), model,
                                   tokens, None if credits is None else [0, credits * CREDIT_USD, 0, 0]))

    # The ledger and the messages describe the same calls. Only the messages have the cache counts, and only the ledger
    # has the calls that write titles. A cancelled reply is in the messages alone.
    replies = {m.get("messageId"): m["usage"] for m in messages if m.get("role") == "assistant" and m.get("usage")}
    for i, event in enumerate((thread.get("usageLedger") or {}).get("events") or []):
        tokens, reply = event.get("tokens") or {}, replies.pop(event.get("toMessageId"), {})
        add(event.get("id") or i, event.get("timestamp"), event,
            [tokens.get("input") or 0, tokens.get("output") or 0,
             reply.get("cacheReadInputTokens") or 0, reply.get("cacheCreationInputTokens") or 0])
    for ident, reply in replies.items():
        add(("message", ident), reply.get("timestamp"), reply,
            [reply.get(k) or 0 for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")])
    return [out]


READERS = [Reader("Amp", files, parse)]
