"""TraeX (TRAE CLI 2.0, Codex rollouts) and the older TRAE CLI (CoCo). Format from agentsview and tokscale (MIT)."""
import glob
import json
import re
from pathlib import Path

from common import HOME, epoch, folder, json_lines

from . import codex
from .common import Reader, prompt_text, row, session

RECORDS = (b'"turn_context"', b'"token_usage_record"', b'"token_count"', b'"history_mutation"')


def traex_files():
    root = glob.escape(str(folder("TRAECLI_HOME", folder("TRAE_HOME", "~/.trae") / "cli")))
    return [f"{root}/{d}/**/*.jsonl{z}" for d in ("sessions", "archived_sessions")
            for z in ("", ".zst") if codex.zstd or not z]


def records(path, out):
    """Usage of a rollout that logs no token_count events. Empty if it has them, as Codex's parser then counts it."""
    model, rows = "unknown", {}
    opener = codex.zstd.open if path.endswith(".zst") else open
    with opener(path, "rb") as fh:
        for pos, line in enumerate(fh):
            if not any(name in line for name in RECORDS):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p, kind = d.get("payload") or {}, d.get("type")
            if p.get("type") == "token_count":
                return []
            if kind == "turn_context":
                model = p.get("model") or model
            elif kind == "history_mutation":
                for item in p.get("items") or []:
                    if item.get("role") == "user":
                        out["prompt"] = out["prompt"] or prompt_text(item.get("content"))
            # A forked thread replays its parent's records.
            elif kind == "token_usage_record" and p.get("thread_id", out["thread"]) == out["thread"]:
                u = p["usage"]
                read, write = u.get("cached_input_tokens", 0), u.get("cache_write_input_tokens", 0)
                key = p.get("response_id") or (out["thread"], pos)
                rows[key] = row(key, epoch(d["timestamp"]), "trae", model,
                                [max(u["input_tokens"] - read - write, 0), u["output_tokens"], read, write], pos=pos)
    return list(rows.values())


def parse_traex(path):
    """Codex's parser also names the thread and its parent, so equal counts are one request only within a family."""
    [out] = codex.parse(path)
    out["rows"] = records(path, out) or [(*r[:3], "trae", *r[4:]) for r in out["rows"]]
    return [out]


def coco_files():
    roots = {HOME / ".cache", HOME / "Library/Caches", folder("XDG_CACHE_HOME", "~/.cache"),
             folder("LOCALAPPDATA", "~/AppData/Local")}
    return [f"{glob.escape(str(root))}/coco/sessions/*/traces.jsonl" for root in roots]


def manifest(path):
    return Path(path).with_name("session.json")


def parse_coco(path):
    meta = json.loads(manifest(path).read_bytes()) if manifest(path).exists() else {}
    extra = meta.get("metadata") or {}
    out = session([], id=meta.get("id") or Path(path).parent.name, cwd=extra.get("cwd"))
    parents, rows = {}, {}
    for pos, d in enumerate(json_lines(path)):
        span = d.get("spanID")
        parents[span] = next((r.get("spanID") for r in d.get("references") or [] if r.get("refType") == "CHILD_OF"), None)
        tags = {t.get("key"): t.get("value") for t in d.get("tags") or []}
        used, made, read, written, created = (int(tags.get(f"usage.{name}_tokens") or 0) for name in
                                              ("input", "output", "cache_read", "cache_write", "cache_creation"))
        # As with OpenAI, input includes the cache reads and output includes reasoning. Two tags name the cache writes.
        tokens = [max(used - read, 0), made, read, max(written, created)]
        if any(tokens):
            # A retry is named "GPT-5.4 #2".
            model = tags.get("model.name") or re.sub(r" #\d+$", "", d.get("operationName") or "") or extra.get("model_name")
            rows[span] = row((d.get("traceID"), span), epoch(d["startTime"]), "trae", (model or "").lower(), tokens, pos=pos)
    # One request logs its counts on up to four nested spans, so only the innermost one counts.
    for span in list(rows):
        above, walked = parents[span], {span}
        while above in parents and above not in walked:
            rows.pop(above, None)
            walked.add(above)
            above = parents[above]
    out["rows"] = list(rows.values())
    return [out]


READERS = [Reader("TraeX", traex_files, parse_traex),
           Reader("Trae CLI", coco_files, parse_coco, lambda path: [manifest(path)])]
