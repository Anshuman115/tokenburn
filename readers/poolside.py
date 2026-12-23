"""Poolside. Format from agentsview (MIT)."""
from pathlib import Path

from common import HOME, epoch, folder, json_lines, setting

from .common import Reader, prompt_text, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_write_input_tokens")  # They do not overlap.


def files():
    homes = ("Library/Application Support/poolside", ".local/state/poolside", "AppData/Roaming/poolside")
    roots = [folder("POOLSIDE_DIR", "")] if setting("POOLSIDE_DIR") else [HOME / home for home in homes]
    return [f"{root}/trajectories/trajectory-*.ndjson" for root in roots]


def parse(path):
    out = session([], id=Path(path).stem.removeprefix("trajectory-"))
    models, model = {}, None
    for d in json_lines(path):
        kind, step = d.get("type"), d.get("step_id")
        if kind == "session.start":
            start = d.get("session_start") or {}
            out["cwd"] = (start.get("working_directories") or [None])[0]
            out["prompt"] = out["prompt"] or prompt_text(start.get("prompt"))
        elif kind == "session.input":
            out["prompt"] = out["prompt"] or prompt_text((d.get("session_input") or {}).get("prompt"))
        elif kind == "tool_call.inference.start":
            request = (d.get("tool_call_inference_start") or {}).get("chat_completion_request") or {}
            if step and request.get("model"):
                models[step] = model = request["model"]
        elif kind == "tool_call.inference.end" and step:
            u = d.get("tool_call_inference_end")
            name = models.pop(step, model)  # A lost start event leaves the latest model.
            if u and name:
                out["rows"].append(row((out["id"], step), epoch(d["timestamp"]), "poolside", name,
                                       [u.get(k) or 0 for k in FIELDS]))
    return [out]


READERS = [Reader("Poolside", files, parse)]
