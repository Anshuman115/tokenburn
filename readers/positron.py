"""Positron Assistant, which stores chats like VS Code does. Format from agentsview (MIT)."""
from pathlib import Path

from common import app_support, folder

from .common import Reader
from .copilot import chat_session, workspace_file


def files():
    root = folder("POSITRON_DIR", app_support("Positron") / "User")
    return [f"{root}/workspaceStorage/*/chatSessions/*.{ext}" for ext in ("json", "jsonl")]


def newer_copy(path):
    """A chat that moved to the edit log format can leave its old .json file behind."""
    return path.with_suffix(".jsonl")


def beside(path):
    path = Path(path)
    return [workspace_file(path), newer_copy(path)]


def parse(path):
    path = Path(path)
    if path.suffix == ".json" and newer_copy(path).exists():
        return []
    return [chat_session(path, everyone=True)]


READERS = [Reader("Positron Assistant", files, parse, beside)]
