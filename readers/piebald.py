"""Piebald. Format from agentsview (MIT)."""
from contextlib import closing

from common import HOME, app_support, clean, database, maker, utc

from .common import Reader, row, session


def files():
    return [f"{root}/app.db" for root in (app_support("piebald"), HOME / ".local/share/piebald")]


def parse(path):
    chats = {}
    with closing(database(path)) as db:
        for c in map(dict, db.execute("""SELECT c.*, p.directory AS project_directory
                                         FROM chats c LEFT JOIN projects p ON p.id = c.project_id""")):
            # Older databases have no current_directory.
            cwd = c.get("worktree_path") or c.get("current_directory") or c["project_directory"]
            chats[c["id"]] = session([], id=f"piebald:{c['id']}", cwd=cwd, title=clean(c["title"]))
        # Deleted chats and disabled branches were paid for too.
        for m in db.execute("SELECT * FROM messages WHERE role = 'assistant' ORDER BY created_at, id"):
            fresh, output, reasoning, read, write = (
                m[f"{k}_tokens"] or 0 for k in ("input", "output", "reasoning", "cache_read", "cache_write"))
            tokens = [fresh, output + reasoning, read, write]  # Piebald's output leaves reasoning out.
            chat = chats.get(m["parent_chat_id"])
            if chat and any(tokens):
                model = m["model"] or "unknown"
                chat["rows"].append(row(m["id"], utc(m["created_at"]), maker(model), model, tokens, pos=m["id"]))
    return list(chats.values())


READERS = [Reader("Piebald", files, parse)]
