"""The state database of VS Code and the editors built from it."""
import sqlite3
from contextlib import closing

from common import app_support, database

from .common import LimitError


def state_file(app):
    return app_support(app) / "User/globalStorage/state.vscdb"


def state_value(app, key):
    """The text an editor saved under this key, or None. Some of them store it as UTF-16 bytes."""
    path = state_file(app)
    if not path.is_file():
        return None
    try:
        with closing(database(path)) as db:
            row = db.execute("SELECT value FROM ItemTable WHERE key = ?", (key,)).fetchone()
    except sqlite3.Error:
        raise LimitError(f"{app}'s saved state could not be read") from None
    value = row and row["value"]
    if isinstance(value, bytes):
        value = value.decode("utf-16-le" if value[1:2] == b"\0" else "utf-8")
    return value and value.strip("\0")
