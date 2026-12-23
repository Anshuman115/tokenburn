"""Zerostack. Format from codeburn (MIT)."""
import json
import sys
from pathlib import Path

from common import app_support, epoch, folder

from .common import Reader, prompt_text, row, session


def files():
    default = (folder("XDG_DATA_HOME", "~/.local/share") / "zerostack" if sys.platform == "linux"
               else app_support("zerostack"))
    return [f"{folder('ZS_DATA_DIR', default)}/sessions/*.json"]


def parse(path):
    d = json.loads(Path(path).read_bytes())
    sid = d.get("id") or path
    out = session([], id=sid, cwd=d.get("working_dir"),
                  prompt=next((text for m in d.get("messages") or [] if m.get("role") == "user"
                               if (text := prompt_text(m.get("content")))), ""))
    # Running totals for the whole session. Cached prompt tokens are already folded into the input. Its own cost total is
    # not used, because models it cannot price add nothing to it.
    tokens = [d.get("total_input_tokens") or 0, d.get("total_output_tokens") or 0, 0, 0]
    if any(tokens):
        out["rows"].append(row(sid, epoch(d.get("updated_at") or d.get("created_at")), d.get("provider"),
                               d.get("model"), tokens))
    return [out]


READERS = [Reader("Zerostack", files, parse)]
