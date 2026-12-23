"""Gemini CLI. Format from tokscale and codeburn (MIT)."""
import hashlib
import json
from pathlib import Path

from common import epoch, folder, json_lines

from .common import Reader, prompt_text, row, session

NAME = "Gemini CLI"


def files():
    # GEMINI_CLI_HOME stands in for the home folder, so .gemini is inside it.
    return [f"{folder('GEMINI_CLI_HOME', '~')}/.gemini/tmp/*/chats/**/*.json*"]


def project_folder(path):
    """The folder in tmp that holds a chat. Subagent chats are one level deeper in chats."""
    return next(p for p in path.parents if p.name == "chats").parent


def projects_file(path):
    return project_folder(path).parents[1] / "projects.json"


def project_path(path):
    """projects.json gives each project a short name. Older versions used the hash of the project's path instead."""
    try:
        projects = json.loads(projects_file(path).read_bytes())["projects"]
    except FileNotFoundError:
        return None
    name = project_folder(path).name
    return next((cwd for cwd, short in projects.items() if name in (short, hashlib.sha256(cwd.encode()).hexdigest())), None)


def parse(path):
    path = Path(path)
    if path.suffix == ".json":  # Older versions: one object that holds every message.
        chat = json.loads(path.read_bytes())
        records = [chat, *chat["messages"]]
    else:
        records = json_lines(path)
    sid, title, prompt, replies = None, "", "", {}
    for r in records:
        sid = sid or r.get("sessionId")
        title = (r.get("$set") or r).get("summary") or title
        if r.get("type") == "user":
            prompt = prompt or prompt_text(r.get("content"))
        elif r.get("type") == "gemini" and r.get("tokens"):
            replies[r["id"]] = r  # A reply is written again as it grows.
    rows = []
    for ident, r in replies.items():
        inp, out, cached, thoughts, tool = (r["tokens"].get(k) or 0 for k in ("input", "output", "cached", "thoughts", "tool"))
        # Google's prompt count includes the cached tokens, so a cached count above it comes from some other meaning.
        fresh = inp - cached if inp >= cached else inp
        rows.append(row(("gemini", sid, ident), epoch(r["timestamp"]), "google-gemini-cli", r.get("model"),
                        [fresh + tool, out + thoughts, cached, 0]))
    return [session(rows, sid, project_path(path), title, prompt)]


READERS = [Reader(NAME, files, parse, beside=lambda path: [projects_file(Path(path))])]
