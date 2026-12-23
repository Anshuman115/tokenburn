"""What every usage reader returns.

A reader module defines READERS, a list of Reader(name, files, parse):
  name   the tool's own name, shown as the CLI in the dashboard
  files  a function that returns glob patterns for its logs, so folder settings are read at run time
  parse  a function that takes one path and returns a list of sessions, made with session()
Each session holds rows, made with row(). A reader never writes, never uses the network and never returns secrets.
"""
import sqlite3
from pathlib import Path
from typing import Callable, NamedTuple

from common import clean


class Reader(NamedTuple):
    name: str
    files: Callable[[], list]
    parse: Callable[[str], list]


def row(key, when, provider, model, tokens, cost=None, account=None, hour_writes=0, speed=1, pos=0):
    """One request.

    key          identifies the request, so copies in forked or resumed sessions count once. Use the tool's own ids.
    when         epoch seconds
    provider     who served it, by the names omp uses where they exist: anthropic, openai, openai-codex, google, xai...
    tokens       [fresh input, output, cache read, cache write]. They do not overlap: take cache reads out of the
                 input if the tool includes them, and add reasoning tokens to the output if it does not.
    cost         [input, output, cache read, cache write] in dollars if the tool logs it, else None to use the price
                 list. If it logs only a total, put it all in the output place.
    account      the email or id the tool logs for this request, or None
    hour_writes  the part of cache write that is kept for an hour, which costs more
    speed        price multiple, such as 2 for a priority tier
    """
    return (key, pos, when, provider or "unknown", model or "unknown", account, tokens, cost, hour_writes, speed)


def session(rows, id=None, cwd=None, title="", prompt="", account=None, **more):
    """One conversation. id defaults to the log path. cwd names the repo. title, or else prompt, names the session."""
    return {"id": id, "cwd": cwd, "title": title, "prompt": prompt, "account": account, "rows": rows, **more}


def prompt_text(content):
    """First real user sentence, skipping injected blocks such as <system-reminder> and AGENTS.md."""
    parts = [content] if isinstance(content, str) else [c.get("text", "") for c in content or [] if isinstance(c, dict)]
    for part in parts:
        part = (part or "").strip()
        if part and part[0] not in "<#":
            return clean(part)
    return ""


def database(path):
    """Open a tool's SQLite file without ever changing it. Rows can be read by column name."""
    db = sqlite3.connect(f"{Path(path).absolute().as_uri()}?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db
