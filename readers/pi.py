"""Pi and the tools that write its log format (Prime Agent, Senpi/OMO, StepCode, Kimchi, GJC, Tau).
Format from tokscale, agentsview and codeburn (MIT)."""
import glob
import json
from pathlib import Path

from common import HOME, clean, epoch, folder, json_lines, setting

from . import omp
from .common import Reader, prompt_text, row, session

PARTS = ("input", "output", "cacheRead", "cacheWrite")


def amounts(usage, exact=False):
    """Tokens and logged cost. Output already includes reasoning, and input excludes both cache counts.

    Pi logs $0 for models it has no price for. exact is for tools that only log a cost they know.
    """
    logged = usage.get("cost") or {}
    cost = [logged.get(k) or 0 for k in PARTS]
    if not any(cost):
        total = logged.get("total")
        cost = [0, total, 0, 0] if total or (exact and total == 0) else None
    return [usage.get(k) or 0 for k in PARTS], cost


def parse(path, exact=False):
    if "subagent-artifacts" in path:  # Kept by the pi-subagents extension. Not session logs.
        return []
    out = session([])
    model = provider = None
    replies = {}  # Entry id -> place in rows.
    with open(path, "rb") as fh:
        for pos, line in enumerate(fh):
            user = not out["prompt"] and b'"user"' in line
            if not (user or any(k in line for k in (b'"usage"', b'"session', b'"model_change"', b'"child_usage'))):
                continue
            try:
                d = json.loads(line)
            except ValueError:  # A line still being written by a live session.
                continue
            kind = d.get("type")
            if kind in ("session", "session_info"):  # Tau has only session_info.
                out["cwd"] = out["cwd"] or d.get("cwd")
                out["title"] = clean(d.get("name") or d.get("title")) or out["title"]
            elif kind == "model_change":
                model, provider = d.get("modelId") or d.get("model") or model, d.get("provider") or provider
            elif kind == "child_usage_attributed":
                # Prime Agent's running total for a reply and its subagents, whose own logs are therefore not read.
                if (i := replies.get(d.get("targetId"))) is not None:
                    r = out["rows"][i]
                    out["rows"][i] = (*r[:6], *amounts(d["aggregateUsage"], exact), *r[8:])
            elif kind in ("message", "compaction", "branch_summary", "usage"):
                m = (d.get("message") or {}) if kind == "message" else d
                if m.get("role") == "user":
                    out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
                    continue
                # Extensions log other kinds of usage for subagents whose own sessions are counted too.
                if not (u := m.get("usage")) or (kind == "usage" and d.get("kind", "cache_warm") != "cache_warm"):
                    continue
                tokens, cost = amounts(u, exact)
                if not any(tokens):
                    continue
                # Summaries and tool results can lack a model. They are not charged to the conversation's model.
                summary = kind in ("compaction", "branch_summary") or m.get("role") == "toolResult"
                logged = m.get("provider")
                if not logged or logged == "unknown":
                    logged = None if summary else provider
                when = epoch(d.get("timestamp") or m.get("timestamp"))
                replies[d.get("id")] = len(out["rows"])
                # Forks and resumed sessions copy entries with their ids and time.
                key = m.get("responseId") or ((d["id"], when) if d.get("id") else (path, pos))
                out["rows"].append(row(key, when, logged, m.get("model") or ("tools/summaries" if summary else model),
                                       tokens, cost, hour_writes=u.get("cacheWrite1h") or 0, pos=pos))
    return [out]


def roots(agent_var, default, *session_vars):
    """The folders that hold a tool's sessions. Moving them leaves the older ones behind, so the default place always counts."""
    homes = {folder(agent_var, default), Path(default).expanduser()}
    moved = {setting(name) for name in session_vars}
    if not any(moved):
        moved = {json.loads(file.read_bytes()).get("sessionDir") for home in homes if (file := home / "settings.json").exists()}
    found = [home / "sessions" for home in homes] + [Path(place).expanduser() for place in moved if place]
    # omp honours Pi's variables, so they can point into omp's folders. Its own reader counts those.
    return [root for root in found if not any(root.is_relative_to(home) for home in omp.homes())]


def logs(*folders):
    return [f"{root}/**/*.jsonl" for root in folders]


def senpi_files():
    omo = HOME / ".omo"  # Senpi's later name and folder. One reader, so copied sessions count once.
    main = [*roots("SENPI_CODING_AGENT_DIR", "~/.senpi/agent", "SENPI_CODING_AGENT_SESSION_DIR"), omo / "agent/sessions"]
    # Its task agents log inside each project, which only the first line of the project's sessions names.
    heads = (next(json_lines(path), {}) for root in main for path in root.glob("**/*.jsonl"))
    projects = {HOME, *(head["cwd"] for head in heads if head.get("cwd"))}
    return logs(*main, omo / "agent/projects/*/senpi-task/children", omo / "memory",
                *(f"{glob.escape(str(project))}/.omo/senpi-task/children" for project in projects))


def gjc_files():
    moved = [folder(name, "") / sub for name, sub in (("GJC_CONFIG_DIR", "agent/sessions"),
                                                      ("XDG_DATA_HOME", "gjc/sessions")) if setting(name)]
    return logs(*roots("GJC_CODING_AGENT_DIR", "~/.gjc/agent"), *moved)


READERS = [
    Reader("Pi", lambda: logs(*roots("PI_CODING_AGENT_DIR", "~/.pi/agent", "PI_CODING_AGENT_SESSION_DIR")), parse),
    Reader("Prime Agent", lambda: logs(*roots("PRIME_AGENT_CODING_AGENT_DIR", "~/.prime/agent", "PRIME_AGENT_SESSION_DIR",
                                              "PRIME_AGENT_CODING_AGENT_SESSION_DIR")), parse),
    Reader("Senpi", senpi_files, parse),
    Reader("StepCode", lambda: logs(*roots("STEP_CODING_AGENT_DIR", "~/.stepcode/agent",
                                           "STEP_CODING_AGENT_SESSION_DIR")), parse),
    Reader("Kimchi", lambda: logs(*roots("KIMCHI_CODING_AGENT_DIR", "~/.config/kimchi/harness")), parse),
    Reader("GJC", gjc_files, parse),
    Reader("Tau", lambda: [f"{HOME}/.tau/sessions/**/*.jsonl"], parse),
]
