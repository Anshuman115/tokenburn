"""Empryo usage ledger. Format from tokscale (MIT)."""
import json
import os
from collections import Counter

from common import HOME, epoch, folder

from .common import Reader, row, session

LOCAL = ("lmstudio", "ollama")  # Models that run on this machine.


def files():
    root = folder("LOCALAPPDATA", HOME / "AppData/Local") / "Empryo" if os.name == "nt" else folder("EMPRYO_HOME", HOME) / ".empryo"
    return [f"{root}/usage/usage-*.jsonl"]


def parse(path):
    out, seen = session([], title="Empryo usage"), Counter()
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            line = line.strip()
            try:
                d = json.loads(line)
            except ValueError:
                continue
            model, provider = d.get("modelId"), d.get("provider") or ""
            fresh, output, read, write = (d.get(k) or 0 for k in ("input", "output", "cacheRead", "cacheWrite"))
            if not model or not (fresh or output or read or write):
                continue
            if read + write <= fresh:  # The input includes the cache.
                fresh -= read + write
            cost = d.get("cost")
            if not cost and provider.lower() not in LOCAL:  # A zero cost means it did not know the price.
                cost = None
            seen[line] += 1  # The lines have no id. Equal ones are separate requests, so they are numbered.
            out["rows"].append(row((line, seen[line]), epoch(d["ts"]), provider, model.removeprefix(provider + "/"),
                                   [fresh, output, read, write], None if cost is None else [0, cost, 0, 0], pos=pos))
    return [out]


READERS = [Reader("Empryo", files, parse)]
