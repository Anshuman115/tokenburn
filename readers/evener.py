"""Evener. Format from agentsview (MIT)."""
import json
from pathlib import Path

from common import epoch, folder, json_lines

from .common import Reader, prompt_text, row, session


def files():
    root = folder("EVENER_DIR", "~/.local/state/evener")
    return [f"{root}/{sub}sessions/*.transcript.jsonl" for sub in ("", "projects/*/")]


def beside(path):
    return [Path(path.removesuffix(".transcript.jsonl") + ".meta.json")]


def parse(path):
    lines = json_lines(path)
    head = next(lines, None)
    if not head:
        return []
    if head.get("format_version") != 2:
        raise ValueError("not an Evener version 2 transcript")
    [meta] = beside(path)
    title = json.loads(meta.read_bytes()).get("name") if meta.exists() else None
    out = session([], head["session_id"], head.get("working_dir"), title or "")
    model, provider = head.get("model"), head.get("profile_id")
    for d in lines:
        turn = d.get("turn") or {}
        kind, u = turn.get("kind"), turn.get("usage")
        if kind == "MODEL_SWITCH":
            switch = turn.get("model_switch") or {}
            model, provider = switch.get("new_model"), switch.get("new_provider")
        elif kind == "USER_INPUT":
            parts = (turn.get("message") or {}).get("content") or []
            out["prompt"] = out["prompt"] or prompt_text([p for p in parts if p.get("kind") == "text"])
        if kind != "ASSISTANT" or not u:
            continue
        # Reasoning is part of the output. One-hour cache writes are logged apart from the other writes.
        hourly = u.get("cache_write_1h_tokens") or 0
        tokens = [u.get("input_tokens") or 0, u.get("output_tokens") or 0, u.get("cache_read_tokens") or 0,
                  (u.get("cache_write_tokens") or 0) + hourly]
        if any(tokens):
            used = turn.get("response_model") or model
            # A fork starts with exact copies of its parent's turns, so the turn itself is the key.
            key = turn.get("stable_turn_id"), turn["timestamp"], used, *tokens
            out["rows"].append(row(key, epoch(turn["timestamp"]), turn.get("response_provider") or provider, used, tokens,
                                   hour_writes=hourly))
    return [out]


READERS = [Reader("Evener", files, parse, beside)]
