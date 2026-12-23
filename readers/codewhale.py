"""CodeWhale, formerly DeepSeek TUI. Format from codeburn and agentsview (MIT)."""
import json
import os
from pathlib import Path

from common import HOME, clean, epoch, folder, setting

from .common import Reader, prompt_text, row, session


def files():
    # CodeWhale copies DeepSeek TUI's sessions over with their ids. Its own copy comes first and is the one that counts.
    roots = [folder("CODEWHALE_HOME", "")] if setting("CODEWHALE_HOME") else [HOME / ".codewhale", HOME / ".deepseek"]
    return [f"{root}/sessions/*.json" for root in roots]


def parse(path):
    d = json.loads(Path(path).read_bytes())
    meta = d.get("metadata") or {}
    if not meta.get("id"):
        return []
    out = session([], id=meta["id"], cwd=meta.get("workspace"), title=clean(meta.get("title")),
                  prompt=next((text for m in d.get("messages") or [] if m.get("role") == "user"
                               if (text := prompt_text(m.get("content")))), ""))
    # A saved $0 is exact. CodeWhale saves no cost at all when it does not know the price.
    dollars = [v for k in ("session_cost_usd", "subagent_cost_usd") if (v := (meta.get("cost") or {}).get(k)) is not None]
    total = meta.get("total_tokens") or 0
    if total or any(dollars):
        # Only one running total is saved, with no split, so it all counts as input.
        when = epoch(meta.get("updated_at") or meta.get("created_at")) or os.path.getmtime(path)
        out["rows"].append(row(meta["id"], when, meta.get("model_provider"), meta.get("model"), [total, 0, 0, 0],
                               [0, sum(dollars), 0, 0] if dollars else None))
    return [out]


READERS = [Reader("CodeWhale", files, parse)]
