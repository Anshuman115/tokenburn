"""Grok CLI (Grok Build). Format from ccusage and codeburn (MIT)."""
import json
import re
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

from common import clean, epoch, folder, json_lines

from .common import Reader, row, session

NAME = "Grok CLI"
# inputTokens is the whole prompt, both cache counts included. outputTokens includes reasoning.
FIELDS = ("inputTokens", "outputTokens", "cachedReadTokens", "cacheCreationTokens")


class Turn(NamedTuple):
    when: float
    usage: dict
    children: list  # Ids of the subagents it started.


def files():
    return [f"{folder('GROK_HOME', '~/.grok')}/sessions/**/updates.jsonl"]


def beside(path):
    # Not the subagents' logs: a subagent is only taken off a turn that ended after it, so that turn is written last.
    return [Path(path).with_name("summary.json")]


def turns(path):
    """Finished turns by id. A turn that is reported again replaces what it said before."""
    found, started = {}, []
    for d in json_lines(path):
        params = d.get("params") or {}
        update, meta = params.get("update") or {}, params.get("_meta") or {}
        if update.get("sessionUpdate") == "subagent_spawned":
            started.append(update.get("child_session_id"))
        elif update.get("sessionUpdate") == "turn_completed" and update.get("usage"):
            when = epoch(meta.get("agentTimestampMs") or d.get("timestamp"))
            ident = update.get("prompt_id") or (meta.get("eventId"), when)
            if ident in found:
                started += found[ident].children
            # Old records put the cost, or the note that it is partial, beside "usage" and not inside it.
            found[ident] = Turn(when, {**update, **update["usage"]}, started)
            started = []
    return found


def by_model(usage, default):
    """{model: counts and cost ticks}. The ticks are dropped when Grok says they are not the whole cost."""
    models = usage.get("modelUsage") or {default: usage}
    out = {}
    for model, u in models.items():
        ticks = u.get("costUsdTicks") or (usage.get("costUsdTicks") if len(models) == 1 else None) or 0
        if any(x.get(note) for x in (usage, u) for note in ("costIsPartial", "usageIsIncomplete")):
            ticks = 0
        out[model] = [u.get(k) or 0 for k in FIELDS] + [ticks]
    return out


def subtract_children(models, sessions, turn):
    """A turn's record also counts the subagents that finished within it, and each has a log of its own."""
    for child in turn.children:
        for log in sessions.glob(f"*/{child}/updates.jsonl"):
            for theirs in turns(log).values():
                if theirs.when > turn.when:
                    continue
                for model, used in by_model(theirs.usage, next(iter(models))).items():
                    own = models.get(model)
                    if own and all(a >= b for a, b in zip(own[:4], used)):
                        models[model] = [max(a - b, 0) for a, b in zip(own, used)]


def parse(path):
    chat = Path(path).parent
    try:
        summary = json.loads((chat / "summary.json").read_bytes())
    except FileNotFoundError:
        summary = {}
    rows = []
    for ident, turn in turns(path).items():
        models = by_model(turn.usage, summary.get("current_model_id") or "unknown")
        subtract_children(models, chat.parents[1], turn)
        for model, (prompt, output, read, write, ticks) in models.items():
            if prompt or output:
                read = min(read, prompt)
                write = min(write, prompt - read)
                # A forked session repeats its parent's turns, with the same id and time. The log says grok-4.7-build for
                # what is sold as grok-4.7. A tick is 1e-10 dollars, and 0 means that Grok did not report the cost.
                rows.append(row((ident, turn.when, model), turn.when, "xai", re.sub(r"(?<=\d)-build", "", model),
                                [prompt - read - write, output, read, write], [0, ticks / 1e10, 0, 0] if ticks else None))
    info = summary.get("info") or {}
    return [session(rows, info.get("id") or chat.name, info.get("cwd") or summary.get("git_root_dir") or unquote(chat.parent.name),
                    clean(summary.get("generated_title") or summary.get("session_summary")))]


READERS = [Reader(NAME, files, parse, beside)]
