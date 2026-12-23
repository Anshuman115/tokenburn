"""LingTai TUI. Format from codeburn (MIT)."""
import glob
import json
import os
from pathlib import Path

from common import HOME, epoch, folder, json_lines, setting

from .common import Reader, row, session


def projects():
    """Folders of the projects LingTai has registered."""
    root = folder("LINGTAI_TUI_GLOBAL_DIR", "~/.lingtai-tui")
    registry = root / "registry.jsonl"
    found = [d.get("path") for d in json_lines(registry)] if registry.exists() else []
    for meta in root.glob("brief/projects/*/meta.json"):
        try:
            found.append(json.loads(meta.read_bytes()).get("project_path"))
        except ValueError:  # One damaged project must not hide the others.
            continue
    return [Path(project) for project in found if project]


def files():
    own = setting("LINGTAI_HOME") or setting("LINGTAI_TUI_HOME")
    if own:
        homes = [Path(p).expanduser() for p in own.split(os.pathsep) if p]
    else:  # Its own home, and the .lingtai folder of every registered project.
        homes = [HOME / ".lingtai", *(project / ".lingtai" for project in projects())]
    # The ledgers of an agent's daemons lie deeper. Their requests are in the agent's own ledger too.
    return [f"{glob.escape(str(home))}/*/logs/token_ledger.jsonl" for home in homes]


def beside(path):
    return [Path(path).parents[1] / ".agent.json"]


def parse(path):
    agent = Path(path).parents[1]
    [manifest] = beside(path)
    about = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    fallback = (about.get("llm") or {}).get("model")
    name = about.get("nickname") or about.get("agent_name") or about.get("address") or agent.name
    project = agent.parents[1]
    out = session([], cwd=None if project == HOME else str(project), title=name)
    for pos, d in enumerate(json_lines(path)):
        total, output, thinking, cached = (d.get(k) or 0 for k in ("input", "output", "thinking", "cached"))
        # input includes the cached part, output does not include thinking.
        tokens = [max(total - cached, 0), output + thinking, cached, 0]
        when = epoch(d.get("ts"))
        if any(tokens) and when:
            out["rows"].append(row((path, pos), when, None, d.get("model") or fallback, tokens))
    return [out]


READERS = [Reader("LingTai TUI", files, parse, beside)]
