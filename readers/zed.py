"""Zed's own agent. Format from codeburn and tokscale (MIT)."""
import glob
import json
import os
from contextlib import closing

from common import HOME, app_support, clean, database, epoch, folder

from .common import Reader, row, session

try:
    from compression import zstd  # Python 3.14. Older versions can only read threads Zed saved as plain JSON.
except ImportError:
    zstd = None

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
PROVIDERS = {"zed.dev": "zed", "openai-subscribed": "openai-codex"}


def files():
    if os.name == "nt":
        root = f"{os.environ.get('LOCALAPPDATA') or HOME / 'AppData/Local'}/Zed"
    elif os.uname().sysname == "Darwin":
        root = app_support("Zed")
    else:
        root = folder("XDG_DATA_HOME", "~/.local/share") / "zed"
    return [f"{glob.escape(str(root))}/threads/threads.db"]


def parse(path):
    out = []
    with closing(database(path)) as db:
        for t in map(dict, db.execute("SELECT * FROM threads")):
            data = t["data"]
            if t["data_type"] == "zstd":
                if not zstd:
                    continue
                data = zstd.decompress(data)
            thread = json.loads(data)
            if thread.get("imported"):  # Shared by someone else, who paid for it.
                continue
            model = thread.get("model") or {}
            requests = {k: [u.get(x) or 0 for x in KEYS]
                        for k, u in (thread.get("request_token_usage") or {}).items()}
            # The per-request map misses requests, so what the thread's own total holds beyond it is one more.
            total = thread.get("cumulative_token_usage") or {}
            requests["remainder"] = [max((total.get(x) or 0) - sum(u[i] for u in requests.values()), 0)
                                     for i, x in enumerate(KEYS)]
            provider = model.get("provider")
            rows = [row((t["id"], k), epoch(t["updated_at"]), PROVIDERS.get(provider, provider), model.get("model"), u)
                    for k, u in requests.items() if any(u)]
            if rows:
                # The folders are sorted by name. The order column holds each one's place in the window.
                places = map(int, (t.get("folder_paths_order") or "0").split(","))
                _, cwd = min(zip(places, (t.get("folder_paths") or "").splitlines()), default=(0, None))
                out.append(session(rows, id=t["id"], cwd=cwd, title=clean(t["summary"])))
    return out


READERS = [Reader("Zed", files, parse)]
