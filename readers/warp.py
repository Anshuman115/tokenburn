"""Warp. Format from codeburn and agentsview (MIT).

Warp keeps one running total per model and conversation, not split into input and output, so it all counts as input.
"""
import json
import os
import re

from common import HOME, clean, database, folder, maker, setting, utc

from .common import Reader, row, session
from .copilot import model_name

CREDIT_USD = 20 / 1500  # warp.dev/pricing: 1,500 credits for $20, quoted in codeburn's src/providers/warp.ts.


def files():
    if setting("WARP_DB_PATH"):
        return [str(folder("WARP_DB_PATH", ""))]
    if os.name == "nt":
        return [f"{os.environ.get('LOCALAPPDATA') or HOME / 'AppData/Local'}/warp/Warp/data/warp.sqlite"]
    if os.uname().sysname == "Darwin":
        base = HOME / "Library/Group Containers/2BBY89MBSN.dev.warp/Library/Application Support"
        return [f"{base}/dev.warp.Warp-{channel}/warp.sqlite" for channel in ("Stable", "Preview")]
    state = folder("XDG_STATE_HOME", "~/.local/state")
    return [f"{state}/warp-terminal{channel}/warp.sqlite" for channel in ("", "-preview")]


def plain_name(shown):
    """"GPT-5.3 Codex (medium reasoning)" -> "gpt-5.3-codex"."""
    return model_name(re.sub(r"\s*\(.*\)$", "", shown).lower().replace(" ", "-"))


def dollars(usage):
    """What Warp charged for the conversation, or None. Which field holds it depends on the version, and 0 means unset."""
    parts = usage.get("total_charged_usage") or {}
    cents = (usage.get("total_provider_cost_in_cents")
             or sum(value or 0 for name, value in parts.items() if name.endswith("_cost_in_cents"))
             or usage.get("total_billed_cost_in_cents"))
    if cents:
        return cents / 100
    return (usage.get("credits_spent") or 0) * CREDIT_USD or None


def first_query(text):
    for item in json.loads(text or "[]"):
        query = (item.get("Query") or {}).get("text") if isinstance(item, dict) else None
        if query:
            return clean(query)
    return ""


def parse(path):
    db = database(path)
    try:
        return [conversation(db, *found) for found in
                db.execute("select conversation_id, conversation_data, last_modified_at from agent_conversations")]
    finally:
        db.close()


def conversation(db, ident, data, modified):
    out = session([], id=ident)
    for text, directory in db.execute(
            "select input, working_directory from ai_queries where conversation_id = ? order by start_ts", (ident,)):
        out["cwd"] = out["cwd"] or directory
        out["prompt"] = out["prompt"] or first_query(text)
        if out["cwd"] and out["prompt"]:
            break
    usage = json.loads(data or "{}").get("conversation_usage_metadata") or {}
    totals = {}
    for entry in usage.get("token_usage") or []:
        used = (entry.get("warp_tokens") or 0) + (entry.get("byok_tokens") or 0)
        if used:
            model = plain_name(entry.get("model_id") or "unknown")
            totals[model] = totals.get(model, 0) + used
    cost = dollars(usage)
    if cost and not totals:
        totals = {"unknown": 0}
    whole = sum(totals.values())
    for model, used in totals.items():
        # One charge covers the conversation. Shared by tokens, so no model is also priced from the table.
        part = used / whole if whole else 1
        out["rows"].append(row((ident, model), utc(modified), maker(model, "warp"), model, [used, 0, 0, 0],
                               None if cost is None else [0, cost * part, 0, 0]))
    return out


READERS = [Reader("Warp", files, parse)]
