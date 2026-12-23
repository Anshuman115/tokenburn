"""Augure Desktop, a fork of Hermes Agent with the same database. Format from agentsview (MIT)."""
import glob
from pathlib import Path

from common import setting

from .common import Reader
from .hermes import parse


def files():
    own = setting("AUGURE_DESKTOP_DIR")
    roots = [Path(root).expanduser() for root in ([own] if own else ["~/.augure-desktop", "~/AppData/Local/augure-desktop"])]
    return [f"{glob.escape(str(root))}/{p}" for root in roots for p in ("state.db", "profiles/*/state.db")]


READERS = [Reader("Augure Desktop", files, parse)]
