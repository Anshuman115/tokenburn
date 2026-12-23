"""Muse Code. Format from CodexBar, agentsview and tokscale (MIT).

Muse Personal is not read: its transcripts hold no token counts.
"""
from pathlib import Path

from common import epoch, folder, json_lines, maker, setting

from .common import Reader, prompt_text, row, session


def files():
    data = setting("XDG_DATA_HOME", "~/.local/share")
    day = f"{folder('MUSE_SESSIONS_DIR', f'{data}/muse/sessions')}/[0-9]*/[0-9]*/[0-9]*/*"
    return [f"{day}/session.jsonl", f"{day}/subagent/*/session.jsonl"]


def parse(path):
    out = session([], id=Path(path).parent.name)
    chosen = {}  # The model and the provider the user picked last.
    for d in json_lines(path):
        payload = d.get("payload") or {}
        if d.get("payload_type") == "runtime.session.metadata":
            chosen = payload.get("record") or {}
            out["cwd"] = out["cwd"] or chosen.get("workspace_root")
            continue
        event = payload.get("event") or {}
        if event.get("kind") == "started":
            out["prompt"] = out["prompt"] or prompt_text(event.get("prompt"))
        # Other kinds with a "usage" are process statistics or repeat a child's turns, which its own log has.
        if event.get("kind") not in ("model_completed", "automated_review_completed"):
            continue
        u, model = event.get("usage") or {}, event.get("model") or ""
        if isinstance(model, dict):  # An automated review describes its model.
            model = model.get("model_id") or ""
        # input_tokens includes both cache counts, and output_tokens includes reasoning.
        read = u.get("cache_read_tokens", u.get("cached_input_tokens")) or 0
        write = u.get("cache_write_tokens") or 0
        tokens = [max((u.get("input_tokens") or 0) - read - write, 0), u.get("output_tokens") or 0, read, write]
        if not any(tokens) or not d.get("recorded_at"):
            continue
        provider = chosen.get("provider_id") if chosen.get("model_id") == model else None
        if provider in (None, "", "muse", "unknown"):  # Muse writes its own name when no provider was picked.
            provider = maker(model, "meta")
        out["rows"].append(row(d.get("id"), epoch(d.get("recorded_at")), provider, model, tokens))
    return [out]


READERS = [Reader("Muse Code", files, parse)]
