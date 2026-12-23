"""Proma. Format from tokscale (MIT)."""
import glob
import json
from pathlib import Path

from common import HOME, clean, epoch, json_lines, maker

from . import pi
from .common import Reader, prompt_text, row, session

DISPLAY = "agent-sessions"  # What the app shows: a copy of the Pi log, or the only record of older sessions.


def files():
    return [f"{HOME / name}/{pattern}" for name in (".proma", ".proma-dev")
            for pattern in (f"{DISPLAY}/*.jsonl", "sdk-config/sessions/**/*.jsonl", "sdk-config/projects/**/*.jsonl")]


def listing(path):
    """What Proma's index says about a display log."""
    index = path.parents[1] / "agent-sessions.json"
    listed = json.loads(index.read_bytes()).get("sessions") or [] if index.exists() else []
    return next((entry for entry in listed if entry.get("id") == path.stem), {})


def native_names(listed):
    """How the name of the session's Pi log ends. The index holds its full path, but that may be another machine's."""
    names = [Path(listed["piSessionFile"]).name] if listed.get("piSessionFile") else []
    return names + ([f"{listed['sdkSessionId']}.jsonl"] if listed.get("sdkSessionId") else [])


def native_log(path, names):
    folder = path.parents[1] / "sdk-config/sessions"
    return next((found for name in names for found in folder.glob(f"**/*{glob.escape(name)}")), None)


def beside(path):
    path = Path(path)
    if path.parent.name != DISPLAY:
        return []
    native = native_log(path, native_names(listing(path)))
    return [path.parents[1] / "agent-sessions.json", *([native] if native else [])]


def parse(path):
    with open(path, "rb") as fh:
        if b'"type":"session"' in fh.readline():  # Sessions run by Proma's Pi engine.
            return pi.parse(path, exact=True)
    file = Path(path)
    display = file.parent.name == DISPLAY
    listed = listing(file) if display else {}
    names, bound = native_names(listed), listed.get("piEntryBindings") or {}
    entries = {}  # Session id of a line -> the ids in the Pi log it was copied from, or None if that log is gone.
    out = session([], title=clean(listed.get("title")))
    for pos, d in enumerate(json_lines(path)):
        m = d.get("message") or {}
        out["cwd"] = out["cwd"] or d.get("cwd")
        if d.get("type") == "user":
            out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
        u = m.get("usage")
        if d.get("type") != "assistant" or not u or m.get("model") == "<synthetic>":
            continue
        uuid, source = d.get("uuid"), d.get("session_id")
        if display and not m.get("id"):  # Copies of Pi replies have no id of their own.
            if source not in entries:
                native = native_log(file, [*names, f"{source}.jsonl"])
                entries[source] = native and {entry.get("id") for entry in json_lines(native)}
            # A reply bound to an entry that the Pi log lost in a crash is only here, so it counts.
            if entries[source] is not None and (uuid not in bound or bound[uuid] in entries[source]):
                continue
        tokens = [u.get(f"{k}_tokens") or 0 for k in ("input", "output", "cache_read_input", "cache_creation_input")]
        if any(tokens):
            model = m.get("model") or "unknown"
            # The reply id is the same in the display log, the SDK transcript and streaming copies.
            out["rows"].append(row(
                m.get("id") or uuid or (path, pos), epoch(d.get("_createdAt") or d["timestamp"]), maker(model), model, tokens,
                hour_writes=(u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0, pos=pos))
    return [out]


READERS = [Reader("Proma", files, parse, beside)]
