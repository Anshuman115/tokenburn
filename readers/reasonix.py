"""DeepSeek Reasonix usage statistics. Format from tokscale (MIT)."""
import os

from common import HOME, app_support, epoch, folder, json_lines, maker, setting

from .common import Reader, row, session


def files():
    default = app_support("reasonix") if os.name == "nt" else HOME / ".reasonix"
    root = folder("REASONIX_STATE_HOME" if setting("REASONIX_STATE_HOME") else "REASONIX_HOME", default)
    return [f"{root}/stats/*.jsonl"]


def parse(path):
    out = session([], title="Reasonix usage")
    for pos, d in enumerate(json_lines(path)):
        # A "turn" line repeats the requests it sums up.
        if d.get("turn") or not d.get("model"):
            continue
        provider, slash, model = d["model"].partition("/")
        if not slash:
            provider, model = maker(d["model"]), d["model"]
        read = d.get("cache_hit") or 0
        fresh = d.get("cache_miss") or max((d.get("prompt") or 0) - read, 0)
        tokens = [fresh, d.get("completion") or 0, read, 0]
        if any(tokens):
            out["rows"].append(row((path, pos), epoch(d["ts"]), provider, model, tokens, pos=pos))
    return [out]


READERS = [Reader("Reasonix", files, parse)]
