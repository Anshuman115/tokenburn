"""Open Interpreter and Augure Code, which write Codex's log format. Format from agentsview (MIT)."""
import json

from common import HOME, folder

from . import codex
from .codex import zstd
from .common import Reader


def served_by(path):
    """The provider, which only the session_meta on the first line names."""
    with (zstd.open if path.endswith(".zst") else open)(path, "rb") as fh:
        try:
            first = json.loads(fh.readline())
        except ValueError:
            return "unknown"
    return (first.get("payload") or {}).get("model_provider") or "unknown"


def parse(path):
    [out] = codex.parse(path)
    provider = served_by(path)
    out["rows"] = [(key, pos, when, provider, *rest) for key, pos, when, _, *rest in out["rows"]]
    out["account"] = None  # An OpenAI id, which says nothing about these tools' own logins.
    return [out]


def rollouts(*roots):
    return [f"{root}/**/*.jsonl{z}" for root in roots for z in ("", ".zst") if zstd or not z]


def interpreter_files():
    home = folder("INTERPRETER_HOME", "~/.openinterpreter")
    return rollouts(home / "sessions", home / "archived_sessions")


READERS = [Reader("Open Interpreter", interpreter_files, parse),
           Reader("Augure Code", lambda: rollouts(HOME / ".augure/sessions"), parse)]
