"""Factory Droid. Format from ccusage, codeburn, agentsview and tokscale (MIT)."""
import json
import re
from pathlib import Path

from common import clean, epoch, folder, json_lines, maker

from .common import Reader, prompt_text, row, session
from .copilot import model_name

LOCKS = {"claude": "anthropic", "gemini": "google", "grok": "xai"}
SETTINGS = ".settings.json"


def files():
    return [f"{folder('DROID_SESSIONS_DIR', '~/.factory/sessions')}/**/*{SETTINGS}"]


def transcript(path):
    """The messages. The settings file beside them has the usage."""
    return [path.removesuffix(SETTINGS) + ".jsonl"]


def plain_name(raw):
    """"custom:Claude-Opus-4.5-[Proxy]-0" -> "claude-opus-4-5". A model the user added ends with its place in the list."""
    name = re.sub(r"\[.*?\]", "", raw)
    if name.startswith("custom:"):
        name = re.sub(r"-+\d+$", "", name.removeprefix("custom:"))
    return model_name(name.strip("- ").lower())


def totals(usage):
    """inputTokens leaves out the cache. thinkingTokens come on top of outputTokens."""
    return [usage.get("inputTokens") or 0, (usage.get("outputTokens") or 0) + (usage.get("thinkingTokens") or 0),
            usage.get("cacheReadTokens") or 0, usage.get("cacheCreationTokens") or 0]


def parse(path):
    with open(path, encoding="utf-8") as fh:
        settings = json.load(fh)
    ident = Path(path).name.removesuffix(SETTINGS)
    out = session([], id=ident)
    replies = []
    log = Path(transcript(path)[0])
    for d in json_lines(log) if log.exists() else []:
        message = d.get("message") or {}
        if d.get("type") == "session_start":
            if d.get("callingSessionId"):  # A subagent. The session that started it has its usage too.
                return []
            out["cwd"], out["title"] = d.get("cwd"), clean(d.get("title"))
        elif message.get("role") == "user":
            out["prompt"] = out["prompt"] or prompt_text(message.get("content"))
        elif message.get("role") == "assistant" and d.get("timestamp"):
            replies.append((d.get("id") or len(replies), epoch(d["timestamp"]), message.get("modelId")))
    if any(model for *_, model in replies):  # Newer logs name the model of every call. The rest are notices.
        replies = [r for r in replies if r[2]]
    if not replies:
        # The lock time is when the provider was chosen. The totals are rewritten later, so the file time is closer.
        replies = [("total", max(Path(path).stat().st_mtime, epoch(settings.get("providerLockTimestamp")) or 0), None)]

    chosen = settings.get("model") or "unknown"
    if chosen == "auto":
        chosen = (settings.get("effectiveFactoryRouterModel") or {}).get("modelId") or chosen
    lock = (settings.get("providerLock") or settings.get("apiProviderLock") or "factory").lower()

    def add(key, when, model, tokens):
        if any(tokens):
            model = plain_name(chosen if model in (None, "auto") else model)
            # Factory's own router serves models of several vendors.
            provider = maker(model, lock) if lock == "factory" else LOCKS.get(lock, lock)
            out["rows"].append(row(key, when, provider, model, tokens))

    # Droid logs one running total per session. An even split over its replies gives each day and model a fair part.
    total, n = totals(settings.get("tokenUsage") or {}), len(replies)
    for i, (key, when, model) in enumerate(replies):
        add((ident, key), when, model, [t * (i + 1) // n - t * i // n for t in total])
    # A subagent's model is not logged, so it is counted as this session's.
    for child, usage in (settings.get("childInclusiveTokenUsageBySessionId") or {}).items():
        add((child, "total"), replies[-1][1], None, totals(usage))
    return [out]


READERS = [Reader("Factory Droid", files, parse, beside=transcript)]
