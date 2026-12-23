"""Cline and its forks (Roo Code, Kilo Code, IBM Bob). Format from ccusage, tokscale and codeburn (MIT)."""
import glob
import json
import re
from functools import partial
from pathlib import Path

from common import HOME, app_support, clean, epoch, folder, maker

from .common import Reader, row, session

EDITORS = ("Code", "Code - Insiders", "Cursor", "Windsurf", "VSCodium")
# From Roo Code 3.29.5 on, tokensIn of Roo and Kilo includes the cached tokens. Before that only for OpenAI.
GROSS_FROM = 1_762_041_600
# Cline logs subagents only as one sum, and keeps the sum of requests that a restored checkpoint removed. Its own totals
# add up all three (getApiMetrics.ts).
COUNTED = ("api_req_started", "subagent_usage", "deleted_api_reqs")
ENVIRONMENT = re.compile(r"<environment_details>(.*?)</environment_details>", re.DOTALL)
MODEL = re.compile(r"<model>([^<]+)</model>")
CWD = re.compile(r"Current Workspace Directory \(([^)]+)\)")
USER_INPUT = re.compile(r"</?user_input[^>]*>")
RESUMED = "this is a legacy conversation, which means tool names may have changed"
PROVIDERS = {"openai-native": "openai", "gemini": "google"}


def tasks(extension, roots):
    return [f"{glob.escape(str(root))}/User/globalStorage/{extension}/tasks/*/ui_messages.json" for root in roots]


def editor_tasks(extension):
    return tasks(extension, [app_support(editor) for editor in EDITORS] + [HOME / ".vscode-server/data"])


def bob_tasks():
    return tasks("ibm.bob-code", [app_support("IBM Bob"), app_support("Bob-IDE")])


def cline_files():
    data = folder("CLINE_DATA_DIR", folder("CLINE_DIR", "~/.cline") / "data")
    sessions = folder("CLINE_SESSION_DATA_DIR", data / "sessions")
    return editor_tasks("saoudrizwan.claude-dev") + [f"{glob.escape(str(data))}/tasks/*/ui_messages.json",
                                                     f"{glob.escape(str(sessions))}/*/*.messages.json"]


def history_of(path):
    return Path(path).with_name("api_conversation_history.json")


def parse_task(path, gross=False):
    log = history_of(path)
    history = log.read_text("utf-8", "replace") if log.exists() else ""
    cwd = CWD.search(history)
    # The file is JSON, so the backslashes of a Windows path are doubled.
    out = session([], id=log.parent.name, cwd=cwd and cwd[1].replace("\\\\", "\\"))
    named = [model for block in ENVIRONMENT.findall(history) for model in MODEL.findall(block)]
    model = named[-1] if named else ""  # Newer versions name the model on each message instead.
    for pos, entry in enumerate(json.loads(Path(path).read_bytes())):
        say, when = entry.get("say"), epoch(entry.get("ts"))
        if say in ("text", "user_feedback"):
            out["prompt"] = out["prompt"] or clean(entry.get("text"))
        if say not in COUNTED or entry.get("partial") or not when:
            continue
        try:
            u = json.loads(entry.get("text") or "")
        except ValueError:
            continue
        read, write = u.get("cacheReads") or 0, u.get("cacheWrites") or 0
        fresh, made, cost = u.get("tokensIn") or 0, u.get("tokensOut") or 0, u.get("cost")
        if not (fresh or made or read or write or cost):
            continue
        protocol = u.get("apiProtocol") or ""
        # A count smaller than the cached part cannot include it.
        if gross and (when >= GROSS_FROM or protocol.endswith("openai")) and fresh >= read + write:
            fresh -= read + write
        info = entry.get("modelInfo") or {}
        model = info.get("modelId") or model
        # "bedrock/anthropic" names the reseller. A bare protocol is only the wire format.
        provider = (protocol.split("/")[0] if "/" in protocol else
                    info.get("providerId") or maker(model, u.get("inferenceProvider") or protocol or "unknown"))
        # The time is Cline's own id for a message, and it survives copying a task from the editor's folder to ~/.cline.
        # A zero cost is also what the extension writes for a model it has no price for.
        out["rows"].append(row((entry["ts"], u.get("tokensIn"), made), when, PROVIDERS.get(provider, provider), model,
                               [fresh, made, read, write], [0, cost, 0, 0] if cost else None, pos=pos))
    return [out]


def manifests(path):
    """The files that describe a log's session. A teammate's log may have none of its own, only the session's."""
    log = Path(path)
    return [log.with_name(log.name.removesuffix(".messages.json") + ".json"), log.with_name(log.parent.name + ".json")]


def cached(u):
    return (u.get("cacheReadTokens") or 0) + (u.get("cacheWriteTokens") or 0)


def parse_session(path):
    """A session of the command line tool, or of the extension from version 4 on."""
    doc = json.loads(Path(path).read_bytes())
    meta, home = (json.loads(m.read_bytes()) if m.exists() else {} for m in manifests(path))
    home = meta or home
    sid = doc.get("sessionId") or Path(path).parent.name
    extra = meta.get("metadata") or {}
    total = extra.get("usage")
    # Cline can import a session of Claude Code, Codex and others. The use up to then is in that tool's own log.
    imported = epoch((extra.get("importedFrom") or {}).get("importedAt")) or 0
    out = session([], id=sid, cwd=home.get("workspace_root") or home.get("cwd"), title=clean(extra.get("title")))
    calls = []
    for pos, message in enumerate(doc.get("messages") or []):
        if message.get("role") == "user":
            content = message.get("content") or []
            texts = [content] if isinstance(content, str) else [c["text"] for c in content if c.get("type") == "text"]
            # Continuing a task of an older version puts that task's total on its last reply. The task's own log has it.
            if any(RESUMED in text for text in texts):
                calls, total = [], None
            elif texts:
                out["prompt"] = out["prompt"] or clean(USER_INPUT.sub("", texts[0]))
        elif u := message.get("metrics"):
            info = message.get("modelInfo") or {}
            # Forked and restored sessions copy messages with their ids.
            key = (message.get("id") or (sid, pos), message.get("ts"))
            calls.append((key, message.get("ts") or meta.get("started_at"), info.get("provider") or meta.get("provider"),
                          info.get("id") or meta.get("model"), u, u.get("cost"), pos))
    if total and not calls:  # An interrupted or older session has only its total.
        calls = [((sid, "total"), meta.get("ended_at") or meta.get("started_at"), meta.get("provider"), meta.get("model"),
                  total, total.get("totalCost") or extra.get("totalCost"), 0)]
    # inputTokens includes the cached tokens, but versions exist that leave them out for Claude. An input smaller than
    # the cached part shows it.
    apart = {(provider, model) for _, _, provider, model, u, _, _ in calls if (u.get("inputTokens") or 0) < cached(u)}
    for key, when, provider, model, u, cost, pos in calls:
        fresh = (u.get("inputTokens") or 0) - (0 if (provider, model) in apart else cached(u))
        tokens = [fresh, u.get("outputTokens") or 0, u.get("cacheReadTokens") or 0, u.get("cacheWriteTokens") or 0]
        if when and epoch(when) > imported and (any(tokens) or cost):  # Failed requests log zeros.
            # A zero cost is also what Cline writes when a subscription pays.
            out["rows"].append(row(key, epoch(when), PROVIDERS.get(provider, provider) or maker(model or ""), model, tokens,
                                   [0, cost, 0, 0] if cost else None, pos=pos))
    return [out]


def parse_cline(path):
    return parse_session(path) if path.endswith(".messages.json") else parse_task(path)


def beside_cline(path):
    return manifests(path) if path.endswith(".messages.json") else [history_of(path)]


def beside_task(path):
    return [history_of(path)]


READERS = [
    Reader("Cline", cline_files, parse_cline, beside_cline),
    Reader("Roo Code", partial(editor_tasks, "rooveterinaryinc.roo-cline"), partial(parse_task, gross=True), beside_task),
    Reader("Kilo Code", partial(editor_tasks, "kilocode.kilo-code"), partial(parse_task, gross=True), beside_task),
    Reader("IBM Bob", bob_tasks, parse_task, beside_task),
]
