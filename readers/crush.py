"""Crush. Format from tokscale and codeburn (MIT).

Only cost is counted: Crush overwrites a session's token columns with each request, so they are not totals.
"""
import glob
import json
import os
from contextlib import closing
from pathlib import Path

from common import HOME, clean, columns, database, epoch, folder, setting

from .common import Reader, row, session


def files():
    """Each project has its own database. Crush lists the projects in projects.json."""
    if own := setting("CRUSH_GLOBAL_DATA"):
        registries = [Path(own).expanduser()]
    else:
        registries = [folder("XDG_DATA_HOME", "~/.local/share") / "crush"]
        if os.name == "nt":
            registries.append(Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData/Local") / "crush")
    out = []
    for registry in registries:
        try:
            projects = json.loads((registry / "projects.json").read_text("utf-8"))["projects"]
        except (FileNotFoundError, ValueError):  # Not there, or Crush is writing it right now.
            continue
        out += [glob.escape(str(Path(p["path"], p["data_dir"], "crush.db"))) for p in projects or []]
    return out


def main_models(db):
    """The provider and model that wrote most of each session's messages. The first versions logged no provider."""
    provider = "provider" if "provider" in columns(db, "messages") else "NULL"
    counts = db.execute(f"SELECT session_id, {provider} AS maker, model FROM messages WHERE model != '' "
                        "GROUP BY 1, 2, 3 ORDER BY COUNT(*), model")
    return {m["session_id"]: (m["maker"], m["model"]) for m in counts}


def parse(path):
    data = Path(path).parent
    cwd = str(data.parent) if data.name == ".crush" else None
    out = []
    with closing(database(path)) as db:
        models = main_models(db)
        # A subagent's cost is already part of its parent's.
        for s in db.execute("SELECT * FROM sessions WHERE parent_session_id IS NULL AND cost > 0"):
            provider, model = models.get(s["id"], (None, None))
            out.append(session([row(s["id"], epoch(s["updated_at"]), provider, model, [0, 0, 0, 0],
                                    [0, s["cost"], 0, 0])], id=s["id"], cwd=cwd, title=clean(s["title"])))
    return out


READERS = [Reader("Crush", files, parse)]
