"""ZCode. Format from ccusage and tokscale (MIT)."""
import glob
from contextlib import closing

from common import columns, database, epoch, folder

from .common import Reader, row, session


def files():
    return [f"{glob.escape(str(folder('ZCODE_HOME', '~/.zcode')))}/cli/db/db.sqlite"]


def parse(path):
    out = {}
    with closing(database(path)) as db:
        cwds = {}
        if columns(db, "session"):
            cwds = dict(db.execute("SELECT id, directory FROM session"))
        for r in map(dict, db.execute("SELECT * FROM model_usage WHERE status = 'completed' AND started_at > 0")):
            used, output, thought, read, write = (max(r.get(c) or 0, 0) for c in (
                "input_tokens", "output_tokens", "reasoning_tokens",
                "cache_read_input_tokens", "cache_creation_input_tokens"))
            # Normally input holds the cache and output the reasoning. A total that counts them on top says otherwise.
            if (read or write or thought) and r.get("computed_total_tokens") == used + output + thought + read + write:
                output += thought
            else:
                used = max(used - read - write, 0)
            model = (r["model_id"] or "").lower()
            if not model or not (used or output or read or write):
                continue
            provider = r.get("provider_id") or ""
            # Z.ai's names include zai-coding-plan, builtin:bigmodel-coding-plan and account:zai-....
            if any(name in provider for name in ("zai", "z.ai", "bigmodel")) or (not provider and model.startswith("glm")):
                provider = "zai"
            sid = r["session_id"]
            if sid not in out:
                out[sid] = session([], id=sid, cwd=cwds.get(sid))
            out[sid]["rows"].append(row(r["id"], epoch(r["started_at"]), provider, model, [used, output, read, write]))
    return list(out.values())


READERS = [Reader("ZCode", files, parse)]
