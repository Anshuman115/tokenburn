"""Qwen Code. Format from ccusage, codeburn and Tokdash (MIT)."""
from common import clean, epoch, folder, json_lines, setting

from .common import Reader, prompt_text, row, session

NAME = "Qwen Code"
FIELDS = ("prompt", "candidates", "thoughts", "cachedContent", "total")


def files():
    root = folder("QWEN_RUNTIME_DIR", setting("QWEN_HOME", "~/.qwen"))
    return [f"{root}/projects/*/chats/**/*.jsonl"]  # ** also finds chats/archive.


def parse(path):
    out = session([])
    for d in json_lines(path):
        kind = d.get("type")
        out["id"] = out["id"] or d.get("sessionId")
        out["cwd"] = out["cwd"] or d.get("cwd")
        if kind == "system" and d.get("subtype") == "custom_title":
            out["title"] = clean(d["systemPayload"].get("customTitle"))
        elif kind == "user":
            out["prompt"] = out["prompt"] or prompt_text((d.get("message") or {}).get("parts"))
        elif kind == "assistant" and (u := d.get("usageMetadata")):
            prompt, shown, thoughts, cached, total = (u.get(f"{k}TokenCount") or 0 for k in FIELDS)
            cached = min(cached, prompt)
            # OpenAI-style providers count thoughts inside candidates, Google-style ones beside them. The total tells which.
            # Without a total it is an OpenAI-style provider.
            output = total - prompt if shown <= total - prompt <= shown + thoughts else shown
            if prompt or output:
                # A branched or archived chat repeats its records with their ids.
                out["rows"].append(row(d["uuid"], epoch(d["timestamp"]), "qwen-portal", d.get("model"),
                                       [prompt - cached, output, cached, 0]))
    return [out]


READERS = [Reader(NAME, files, parse)]
