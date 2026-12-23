"""LM Studio local server logs. Format from tokscale (MIT)."""
import json
import os
import re
from datetime import datetime
from pathlib import Path

from common import folder

from .common import Reader, row, session

# A key with a backslash before its quote is text inside a message, not part of the reply.
USAGE = re.compile(r'(?<!\\)"usage"\s*:\s*(?=\{)')
STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]\[", re.M)
ID = re.compile(r'(?<!\\)"id"\s*:\s*"((?:chatcmpl-|cmpl-|resp_)[^"\\]*)"')
MODEL = re.compile(r'(?<!\\)"model"\s*:\s*"([^"\\]+)"')


def files():
    return [f"{folder('LM_STUDIO_HOME', '~/.lmstudio')}/server-logs/**/*.log"]


def split(u):
    """[fresh input, output, cache read, cache write] from OpenAI's two ways to report usage. The input includes the cache."""
    prompt = u.get("prompt_tokens") or u.get("input_tokens") or 0
    output = u.get("completion_tokens") or u.get("output_tokens") or 0
    details = u.get("prompt_tokens_details") or u.get("input_tokens_details") or {}
    read = min(details.get("cached_tokens") or 0, prompt)
    write = min(details.get("cache_creation_input_tokens") or 0, prompt - read)
    return [prompt - read - write, output, read, write]


def parse(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    out, start = session([]), 0
    decoder = json.JSONDecoder()
    for found in USAGE.finditer(text):
        try:
            u, end = decoder.raw_decode(text, found.end())
        except ValueError:
            continue
        # The reply's id, model and log time come between the previous usage block and this one.
        before, start = text[start:found.start()], end
        ids, models, stamps = ID.findall(before), MODEL.findall(before), STAMP.findall(before)
        tokens = split(u)
        if any(tokens):
            when = datetime.fromisoformat(stamps[-1]).timestamp() if stamps else os.path.getmtime(path)
            # These models run on this machine, so they cost nothing.
            out["rows"].append(row(ids[-1] if ids else (path, found.start()), when, "lmstudio",
                                   models[-1] if models else None, tokens, [0, 0, 0, 0], pos=found.start()))
    return [out]


READERS = [Reader("LM Studio", files, parse)]
