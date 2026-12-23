"""What every usage reader returns.

A reader module defines READERS, a list of Reader(name, files, parse):
  name   the tool's own name, shown as the CLI in the dashboard
  files  a function that returns glob patterns for its logs, so folder settings are read at run time
  parse  a function that takes one path and returns a list of sessions, made with session()
  beside a function that takes one path and returns the other files parse reads for it. Results are kept until one of
         these files changes. Leave it out if parse reads only its own path.
Each session holds rows, made with row(). A reader never writes, never uses the network and never returns secrets.
"""
from collections.abc import Callable
from typing import NamedTuple

from common import clean


class Reader(NamedTuple):
    name: str
    files: Callable[[], list]
    parse: Callable[[str], list]
    beside: Callable[[str], list] = lambda path: []


def row(key, when, provider, model, tokens, cost=None, account=None, hour_writes=0, speed=1, pos=0):
    """One request.

    key          identifies the request, so copies in forked or resumed sessions count once. Use the tool's own ids.
    when         epoch seconds
    provider     who served it, by the names omp uses where they exist: anthropic, openai, openai-codex, google, xai...
    tokens       [fresh input, output, cache read, cache write]. They do not overlap: take cache reads out of the
                 input if the tool includes them, and add reasoning tokens to the output if it does not.
    cost         [input, output, cache read, cache write] in dollars if the tool logs it, else None to use the price
                 list. If it logs only a total, put it all in the output place. A logged cost is final, even $0: if
                 the tool writes 0 when it does not know the price, pass None.
    account      the email or id the tool logs for this request, or None
    hour_writes  the part of cache write that is kept for an hour, which costs more
    speed        price multiple, such as 2 for a priority tier
    """
    model = model or "unknown"
    if model.startswith("claude-"):  # Some tools write claude-sonnet-4.5 for claude-sonnet-4-5.
        model = model.replace(".", "-")
    return (key, pos, when, provider or "unknown", model, account, tokens, cost, hour_writes, speed)


def session(rows, id=None, cwd=None, title="", prompt="", account=None, thread=None, parent=None, **more):
    """One conversation. A row without a time belongs to no day, so it is left out.

    id              defaults to the log path
    cwd             names the repo
    title, prompt   the session's name, or else its first question
    thread, parent  for tools whose requests have no id, so row keys are only their counts: this thread and the one it
                    was forked from. Equal keys are then the same request only within one family of threads.
    """
    return {"id": id, "cwd": cwd, "title": title, "prompt": prompt, "account": account, "thread": thread,
            "parent": parent, "rows": [r for r in rows if r[2]], **more}


def prompt_text(content):
    """First real user sentence, skipping injected blocks such as <system-reminder> and AGENTS.md."""
    parts = [content] if isinstance(content, str) else [c.get("text", "") for c in content or [] if isinstance(c, dict)]
    for part in parts:
        part = (part or "").strip()
        if part and part[0] not in "<#":
            return clean(part)
    return ""
