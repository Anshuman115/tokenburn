"""OpenClaude and Claude Cowork, which write Claude Code's log format. Format from codeburn and agentsview (MIT)."""
import json
import os
from pathlib import Path

from common import app_support, clean, folder, maker, setting

from . import claude
from .common import Reader


def parse(path):
    [out] = claude.parse(path)
    # Claude Code's reader calls every request anthropic. These tools can use any model.
    out["rows"] = [(key, pos, when, maker(model), model, *rest) for key, pos, when, _, model, *rest in out["rows"]]
    return [out]


def descriptions(path):
    """The file that describes a Cowork session, next to the folder that holds its .claude/projects."""
    home = next(p for p in Path(path).parents if p.name == ".claude").parent
    # The folder is local_<id>, or with a third-party model only the first part of the id.
    return [p for p in (home.with_name(home.name + ".json"), *home.parent.glob(f"local_{home.name}*.json")) if p.exists()]


def parse_cowork(path):
    [out] = parse(path)
    for description in descriptions(path):
        about = json.loads(description.read_text())
        out["title"] = clean(about.get("title")) or out["title"]
        out["account"] = about.get("emailAddress")
        # The logged cwd is a folder inside the sandbox, not the person's project.
        out["cwd"] = (about.get("userSelectedFolders") or [None])[0]
    return [out]


def openclaude_files():
    return [f"{folder('OPENCLAUDE_CONFIG_DIR', '~/.openclaude')}/projects/**/*.jsonl"]


def cowork_files():
    roots = [app_support("Claude"), app_support("Claude-3p")]
    if os.name == "nt":  # The Store build, its newer data folder and third-party mode.
        local = setting("LOCALAPPDATA")
        roots += [f"{local}/Packages/*Claude_*/LocalCache/Roaming/Claude", f"{local}/Claude-Data/*laude_*",
                  f"{local}/Claude-3p"]
    # <organisation>/<workspace>/<session>, one folder deeper for dispatched agents.
    return [f"{root}/local-agent-mode-sessions/{depth}/.claude/projects/**/*.jsonl"
            for root in roots for depth in ("*/*/*", "*/*/*/*")]


READERS = [Reader("OpenClaude", openclaude_files, parse),
           Reader("Claude Cowork", cowork_files, parse_cowork, descriptions)]
