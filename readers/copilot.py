"""GitHub Copilot CLI, desktop app, VS Code and Visual Studio. Format from tokscale, codeburn, ccusage and agentsview (MIT).

One request can be in four places: the CLI's log, its session-store.db, the desktop app's data.db and a VS Code chat.
- The log and the store record single requests. Both give a request the same key, so it counts once.
- The log's exit records and data.db hold totals. Only what no single request explains is added.
- A VS Code chat that ran through the CLI is left to the CLI, whose copy is complete.
"""
import json
import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlparse
from urllib.request import url2pathname

from common import HOME, app_support, columns, database, epoch, folder, json_lines, maker, utc

from .common import Reader, prompt_text, row, session

NAME = "GitHub Copilot"
# The input count includes both cache counts, and the output count includes reasoning.
FIELDS = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")
COLUMNS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "total_nano_aiu")
ZERO = (0, 0, 0, 0, 0)


class Call(NamedTuple):
    when: float
    model: str
    counts: tuple  # Input, output, cache read, cache write, and what it cost in nano AI credits.


def cli_home():
    return folder("COPILOT_HOME", "~/.copilot")


def files():
    cli = ("session-state/*/events.jsonl", "session-state/*.jsonl", "session-store.db", "data.db")
    chats = [app_support(editor) / "User" / place for editor in ("Code", "Code - Insiders", "VSCodium")
             for place in ("workspaceStorage/*/chatSessions", "globalStorage/emptyWindowChatSessions")]
    traces = [HOME / cache / "VSGitHubCopilotLogs/traces" for cache in ("AppData/Local/Temp", "Library/Caches", ".cache")]
    return ([f"{cli_home()}/{name}" for name in cli] + [f"{place}/*.json*" for place in chats]
            + [f"{place}/*_VSGitHubCopilot_traces.jsonl" for place in traces])


def archives(log):
    """The CLI moves the start of a long log to events.1.jsonl, then events.2.jsonl and so on."""
    return sorted(log.parent.glob("events.[0-9]*.jsonl"), key=lambda p: (len(p.name), p.name))


def beside(path):
    path = Path(path)
    if path.name == "data.db":
        return [path.with_name("session-store.db"), *path.parent.glob("session-state/*/events*.jsonl")]
    if path.name == "events.jsonl":
        return [path.parents[2] / "session-store.db", *archives(path)]
    if path.parent.name == "session-state":
        return [path.parents[1] / "session-store.db"]
    if is_chat(path):
        home = cli_home()
        return [workspace_file(path), home / "session-store.db", *home.glob(f"session-state/{path.stem}/events*.jsonl")]
    return []


def model_name(name):
    """"-1m" marks the long-context variant of a model."""
    return re.sub(r"-1m(-internal)?$", "", name or "unknown")


# ---------- the CLI and the desktop app ----------


def add_request(calls, seen, sid, call):
    """The log and the store share no request id, but they agree on the counts, so the session and the counts are the key.
    A number keeps two requests with equal counts apart."""
    tokens = call.counts[:4]
    seen[sid, tokens] += 1
    calls["request", sid, *tokens, seen[sid, tokens]] = call


def rows_of(calls):
    rows = []
    for key, (when, model, (inp, out, read, write, nano)) in calls.items():
        rows.append(row(key, when, "github-copilot", model_name(model), [max(inp - read - write, 0), out, read, write],
                        # 1e9 nano credits are one credit, which is $0.01. It is 0 where Copilot logged no charge.
                        [0, nano / 1e11, 0, 0] if nano else None))
    return rows


def stored_calls(path, only=None):
    """{session: (folder, calls)} from session-store.db, which has one row for each request."""
    if not path.exists():
        return {}
    db = database(path)
    try:
        if not columns(db, "assistant_usage_events"):
            return {}  # Before CLI 1.0.80 or so.
        found = db.execute("select e.*, s.cwd from assistant_usage_events e left join sessions s on s.id = e.session_id"
                           " where ?1 is null or e.session_id = ?1 order by e.id", (only,)).fetchall()
    finally:
        db.close()
    out, seen = {}, Counter()
    for r in map(dict, found):
        counts = tuple(r.get(c) or 0 for c in COLUMNS)  # Older stores lack some columns.
        if any(counts):
            sid = r["session_id"]
            add_request(out.setdefault(sid, (r["cwd"], {}))[1], seen, sid, Call(utc(r["created_at"]), r["model"], counts))
    return out


def store(path):
    return [session(rows_of(calls), sid, cwd) for sid, (cwd, calls) in stored_calls(Path(path)).items()]


def log_events(path):
    """Each event once, oldest first. A new log repeats some events of the archive before it, with their ids."""
    seen = set()
    for file in (*archives(path), path):
        with open(file, "rb") as fh:
            for line in fh:
                if b'"session.' not in line and b'"user.message"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("id") not in seen:
                    yield d
                if d.get("id"):
                    seen.add(d["id"])


def logged_calls(path):
    """(calls, folder, first question) from the CLI's log of one session."""
    in_folder = path.name == "events.jsonl"  # Older versions wrote session-state/<id>.jsonl.
    sid, home = (path.parent.name, path.parents[2]) if in_folder else (path.stem, path.parents[1])
    started, cwd, prompt, calls, seen, exits = 0, None, "", {}, Counter(), []
    for d in log_events(path):
        kind, data = d.get("type"), d.get("data") or {}
        if kind == "session.start":
            started, cwd = epoch(d["timestamp"]), (data.get("context") or {}).get("cwd")
        elif kind == "user.message":
            prompt = prompt or prompt_text(data.get("content"))
        elif kind == "session.shutdown":
            exits.append((d["id"], epoch(d["timestamp"]), data))
        elif kind == "session.usage_record":
            u = data.get("usage") or {}
            counts = (*(u.get(k) or 0 for k in FIELDS), (u.get("copilotUsage") or {}).get("totalNanoAiu") or 0)
            when = epoch(d.get("occurredAt") or d["timestamp"])
            source = (u.get("accounting") or {}).get("sourceSessionId")
            # A forked session starts with its parent's events, which are older than the fork. They count for the parent.
            if any(counts) and (source or when >= started):
                add_request(calls, seen, source or sid, Call(when, u.get("model"), counts))
    if exits:
        known = stored_calls(home / "session-store.db", sid).get(sid, (None, {}))[1] | calls
        calls |= exit_calls(exits, known.values(), started)
    return calls, cwd, prompt


def exit_calls(exits, known, started):
    """What the CLI's running totals hold beyond the known requests. The CLI logs these totals each time it exits, and
    older versions log nothing else."""
    calls, previous = {}, {}
    for ident, when, data in exits:
        for name, metrics in (data.get("modelMetrics") or {}).items():
            usage = metrics.get("usage") or {}
            total = (*(usage.get(k) or 0 for k in FIELDS), metrics.get("totalNanoAiu") or 0)
            before, since = previous.get(name, (ZERO, 0))
            previous[name] = total, when
            if when < started:  # Copied from the parent of a fork.
                continue
            if total[0] < before[0]:  # Compaction can restart the token counts, but not the credits.
                before = (0, 0, 0, 0, before[4])
            requests = [c.counts for c in known if c.model == name and since < c.when <= when]
            rest = tuple(max(t - b - sum(done), 0) for t, b, *done in zip(total, before, *requests))
            if any(rest[:4]):
                model = data.get("currentModel") if name == "auto" else name
                calls["exit", ident, name] = Call(when, model, rest)
    return calls


def events_log(path):
    calls, cwd, prompt = logged_calls(path)
    return [session(rows_of(calls), path.parent.name if path.name == "events.jsonl" else path.stem, cwd, prompt=prompt)]


def desktop(path):
    """The desktop app keeps one running total for each session."""
    db = database(path)
    try:
        totals = db.execute("select * from sessions where total_input_tokens > 0 or total_output_tokens > 0").fetchall()
    finally:
        db.close()
    stored, out = stored_calls(path.with_name("session-store.db")), []
    for s in totals:
        sid, cwd, prompt = s["id"], None, ""
        known = stored.get(sid, (None, {}))[1]
        log = path.parent / "session-state" / sid / "events.jsonl"
        if log.exists():
            calls, cwd, prompt = logged_calls(log)
            known = known | calls
        total = (s["total_input_tokens"], s["total_output_tokens"], s["total_cached_tokens"], 0, s["total_nano_aiu"])
        used = map(sum, zip(ZERO, *(c.counts for c in known.values())))
        inp, output, read, write, nano = (max((t or 0) - n, 0) for t, n in zip(total, used))
        if inp or output:
            rest = Call(utc(s["created_at"]), s["model"], (inp, output, min(read, inp), write, nano))
            out.append(session(rows_of({("desktop", sid): rest}), sid, cwd, s["title"] or "", prompt))
    return out


# ---------- VS Code and Visual Studio ----------


def is_chat(path):
    return path.parent.name in ("chatSessions", "emptyWindowChatSessions")


def workspace_file(chat):
    return chat.parents[1] / "workspace.json"


def workspace(chat):
    """The project folder of a VS Code chat. A chat in a window without a folder has none."""
    try:
        uri = json.loads(workspace_file(chat).read_bytes()).get("folder")
    except FileNotFoundError:
        return None
    return uri and url2pathname(urlparse(uri).path)


def apply_edit(chat, edit, removed):
    """Kind 1 sets a value and kind 2 adds to a list, which it first cuts at "i"."""
    *parents, last = edit["k"]
    target = chat
    for key in parents:
        target = target[key]
    if edit["kind"] == 1:
        target[last] = edit["v"]
    elif edit["kind"] == 2:
        items = target.setdefault(last, [])
        if "i" in edit:
            if edit["k"] == ["requests"]:
                removed += items[edit["i"]:]
            del items[edit["i"]:]
        items += edit.get("v") or []


def replay(path):
    """A newer chat file is a log of edits to one object. Kind 0 sets the whole object."""
    chat, removed = {}, []
    for edit in json_lines(path):
        if edit["kind"] == 0:
            chat = edit["v"]
        elif edit["k"][0] in ("requests", "customTitle"):
            try:
                apply_edit(chat, edit, removed)
            except LookupError:  # The line that added this request was cut off.
                continue
    chat["requests"] = chat.get("requests", []) + removed  # A removed request has still used its tokens.
    return chat


def chat_session(path, everyone=False):
    """One VS Code chat. Other extensions' models count only if everyone is set."""
    chat = replay(path) if path.suffix == ".jsonl" else json.loads(path.read_bytes() or b"{}")
    out = session([], chat.get("sessionId") or path.stem, workspace(path), chat.get("customTitle") or "")
    for n, r in enumerate(chat.get("requests") or []):
        out["prompt"] = out["prompt"] or prompt_text((r.get("message") or {}).get("text"))
        meta = (r.get("result") or {}).get("metadata") or {}
        vendor, _, name = (r.get("modelId") or "").rpartition("/")
        resolved = meta.get("resolvedModel")  # Only Copilot's own extension logs it.
        if not (everyone or resolved or vendor == "copilot"):
            continue
        model = model_name(resolved or name)
        if totals := r.get("modelTotals"):  # All rounds of the request. The counts below are only its last round.
            inp, output, read = (sum(t.get(k) or 0 for t in totals) for k in ("inputTokens", "outputTokens", "cachedTokens"))
            # Copilot's own engine counts the cached tokens as input too, and the Claude engine does not.
            tokens = [inp - read if inp >= read else inp, output, read, 0]
        else:
            tokens = [meta.get("promptTokens") or r.get("promptTokens") or 0,
                      r.get("completionTokens") or meta.get("outputTokens") or 0, 0, 0]
        credits = r.get("copilotCredits")  # One is $0.01.
        if any(tokens) or credits:
            out["rows"].append(row(r.get("requestId") or (out["id"], n), epoch(r.get("timestamp") or chat.get("creationDate")),
                                   "github-copilot" if vendor in ("copilot", "") else maker(model, vendor), model, tokens,
                                   None if credits is None else [0, credits / 100, 0, 0]))
    return out


def vscode(path):
    home = cli_home()
    log = home / "session-state" / path.stem / "events.jsonl"
    if stored_calls(home / "session-store.db", path.stem) or log.exists() and logged_calls(log)[0]:
        return []
    return [chat_session(path)]


def visual_studio(path):
    """OpenTelemetry spans, one file for many conversations."""
    chats = {}
    for d in json_lines(path):
        for span in (s for r in d["resourceSpans"] for scope in r["scopeSpans"] for s in scope["spans"]):
            a = {x["key"]: x["value"].get("stringValue") or x["value"].get("intValue") for x in span["attributes"]}
            tokens = [int(a.get(f"gen_ai.usage.{k}_tokens") or 0) for k in ("input", "output")] + [0, 0]
            # Agent spans repeat the sum of their chat spans, so only chat spans count.
            if any(tokens) and (a.get("gen_ai.operation.name") == "chat" or span["name"].startswith("chat ")):
                chats.setdefault(a.get("gen_ai.conversation.id"), []).append(row(
                    ("span", span["traceId"], span["spanId"]), epoch(int(span["startTimeUnixNano"])), "github-copilot",
                    a.get("gen_ai.response.model") or a.get("gen_ai.request.model"), tokens))
    return [session(rows, sid) for sid, rows in chats.items()]


def parse(path):
    path = Path(path)
    if path.name == "session-store.db":
        return store(path)
    if path.name == "data.db":
        return desktop(path)
    if path.name.endswith("_VSGitHubCopilot_traces.jsonl"):
        return visual_studio(path)
    return vscode(path) if is_chat(path) else events_log(path)


READERS = [Reader(NAME, files, parse, beside)]
