"""Quick Desktop. Format from codeburn (MIT). Only the metrics logs hold token counts; the chat database has none."""
import json
from pathlib import Path

from common import epoch, folder, json_lines

from .common import Reader, row, session


def files():
    root = folder("QUICKWORK_HOME", "~/.quickwork")
    profiles = root / "profiles.json"
    entries = json.loads(profiles.read_bytes()).get("entries") or [] if profiles.exists() else []
    bases = {root, *(root / e["data_path"] for e in entries if e.get("data_path"))}
    return [f"{base}/metrics/metrics-????-??-??.jsonl" for base in bases]


def parse(path):
    found, day = {}, Path(path).stem.removeprefix("metrics-")
    for d in json_lines(path):
        if not {"Model", "InputTokens", "OutputTokens"} <= d.keys():  # Other metrics share the file.
            continue
        model, tokens, cost, sid = d["Model"], [d["InputTokens"], d["OutputTokens"], 0, 0], d.get("CostUSD"), d.get("session_id")
        when = epoch((d.get("_aws") or {}).get("Timestamp")) or epoch(f"{day}T00:00:00+00:00")
        out = found.setdefault(sid, session([], sid or Path(path).name))
        out["rows"].append(row((sid or path, when, model, *tokens), when, None, model, tokens,
                               None if cost is None else [0, cost, 0, 0]))
    return list(found.values())


READERS = [Reader("Quick Desktop", files, parse)]
