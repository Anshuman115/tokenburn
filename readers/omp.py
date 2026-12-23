"""Oh My Pi. Accounts come from the credential id on each request and the pins between them, see Accounts in collect.py."""
import json
from collections import defaultdict

from common import clean, epoch, folder
from .common import Reader, prompt_text, session

NAME = "omp"


def root():
    return folder("PI_CODING_AGENT_DIR", "~/.omp/agent")


def parse(path):
    out = session([], pins=defaultdict(list))
    models, compactions = {}, []
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            head = line[:40]
            request = head.startswith((b'{"type":"message"', b'{"type":"model_usage"'))
            if request:
                user = not out["prompt"] and b'"role":"user"' in line
                if not user and b'"usage":{' not in line:
                    continue
            elif head.startswith(b'{"type":"compaction"'):
                if b'"openaiRemoteCompaction"' not in line:
                    continue
            elif not head.startswith((b'{"type":"session"', b'{"type":"title', b'{"type":"credential_pin"')):
                continue
            try:
                d = json.loads(line)
            except ValueError:  # A line still being written by a live session.
                continue
            if d["type"] == "session":
                out["cwd"] = d.get("cwd")
                out["title"] = out["title"] or clean(d.get("title"))
            elif d["type"] == "credential_pin":
                out["pins"][d["provider"]].append((pos, d["hash"]))
            elif d["type"] == "compaction":
                remote = (d.get("preserveData") or {}).get("openaiRemoteCompaction") or {}
                if u := remote.get("usage"):
                    provider, read = remote.get("provider") or "openai-codex", u.get("cachedInputTokens", 0)
                    compactions.append((
                        (d["id"], d["timestamp"]), pos, epoch(d["timestamp"]), provider, models.get(provider, "unknown"),
                        None, [u["inputTokens"] - read, u["outputTokens"], read, 0], [0, 0, 0, 0], 0, 1))
            elif not request:
                out["title"] = clean(d.get("title")) or out["title"]
            else:
                m = d.get("message", d)
                if m.get("role") == "user":
                    out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                    continue
                u = m.get("usage")
                if not u or (d["type"] == "message" and m.get("role") != "assistant"):
                    continue
                c = u.get("cost") or {}
                models[m.get("provider")] = m.get("model") or "unknown"
                out["rows"].append((
                    (d["id"], d["timestamp"]), pos, epoch(d["timestamp"]), m.get("provider") or "unknown",
                    m.get("model") or "unknown", m.get("credentialId"),
                    [u.get(k, 0) for k in ("input", "output", "cacheRead", "cacheWrite")],
                    [c.get(k, 0) or 0 for k in ("input", "output", "cacheRead", "cacheWrite")],
                    (u.get("cttl") or {}).get("ephemeral1h") or 0, 1))
    # Older omp versions log the cost of shortening a thread only inside the compaction entry.
    counted = {(sum(r[6]) - r[6][1], r[6][1]) for r in out["rows"]}
    out["rows"] += [c for c in compactions if (sum(c[6]) - c[6][1], c[6][1]) not in counted]
    out["pins"] = dict(out["pins"])
    return [out]


READERS = [Reader(NAME, lambda: [f"{root()}/sessions/**/*.jsonl"], parse)]
