"""Augment (Auggie CLI). Format from tokscale (MIT)."""
import glob
import json
import os
import re

from common import HOME, epoch, maker

from .common import Reader, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def files():
    return [f"{glob.escape(str(HOME))}/.augment/sessions/*.json"]


def parse(path):
    with open(path, "rb") as fh:
        data = json.load(fh)
    sid = data.get("sessionId") or os.path.basename(path).removesuffix(".json")
    default = (data.get("agentState") or {}).get("modelId")
    out = session([], id=sid)
    for pos, turn in enumerate(data.get("chatHistory") or []):
        exchange = turn.get("exchange") if isinstance(turn, dict) else None
        if not exchange or turn.get("completed") is not True:
            continue
        # A later count in the same turn replaces the earlier ones, so they are not added up.
        usages = [n.get("token_usage") or {} for n in exchange.get("response_nodes", [])]
        counts = [[u.get(f) or 0 for f in FIELDS] for u in usages]
        tokens = next((c for c in reversed(counts) if any(c)), None)
        if not tokens:
            continue
        # Augment writes "gpt-5-4" for gpt-5.4.
        model = re.sub(r"^(gpt|grok)-(\d+)-(\d+)", r"\1-\2.\3", exchange.get("model_id") or default or "unknown")
        when = epoch(turn.get("finishedAt")) or os.path.getmtime(path)
        key = exchange.get("request_id") or (sid, turn.get("sequenceId", pos))
        out["rows"].append(row(key, when, maker(model, "augment"), model, tokens, pos=pos))
    return [out]


READERS = [Reader("Augment", files, parse)]
