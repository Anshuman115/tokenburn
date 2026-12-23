"""Claude Code."""
import json

from common import HOME, clean, epoch, folder
from .common import Reader, prompt_text, session

NAME = "Claude Code"


def files():
    roots = {folder("CLAUDE_CONFIG_DIR", "~/.claude"), HOME / ".claude", HOME / ".config/claude"}
    return [f"{root}/projects/**/*.jsonl" for root in roots]


def parse(path):
    out = session([])
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            title = b'"type":"custom-title"' in line
            usage = b'"usage"' in line and b'"assistant"' in line
            user = not out["prompt"] and b'"type":"user"' in line
            if not (title or usage or user):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            out["id"] = out["id"] or d.get("sessionId")
            out["cwd"] = out["cwd"] or d.get("cwd")
            if d.get("type") == "custom-title":
                out["title"] = clean(d.get("customTitle"))
                continue
            m = d.get("message") or {}
            if d.get("type") == "user":
                out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                continue
            u = m.get("usage")
            if d.get("type") != "assistant" or not u or m.get("model") == "<synthetic>":
                continue
            # The main counts leave out calls to the advisor model, which are listed separately.
            calls = [(None, m.get("model"), u)] + [
                (i, x.get("model"), x) for i, x in enumerate(u.get("iterations") or []) if x.get("type") == "advisor_message"]
            for part, model, u in calls:
                out["rows"].append((
                    (m.get("id"), d.get("requestId"), part), pos, epoch(d["timestamp"]), "anthropic", model or "unknown", None,
                    [u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                             "cache_creation_input_tokens")],
                    None, (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0), 1))
    return [out]


READERS = [Reader(NAME, files, parse)]
