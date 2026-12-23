"""Tencent CodeBuddy and WorkBuddy, which share a format. Format from tokscale and agentsview (MIT)."""
import json
import os
import re
from datetime import datetime

from common import HOME, app_support, epoch, json_lines, maker, setting

from .common import Reader, prompt_text, row, session

PREPARED = re.compile(r"\[CraftInvokableAgent\]\s*\[([^\]]+)\].*Model prepared:\s*(.+)")
USED = re.compile(r"\[AgentReporter\]\s*\[([^\]]+)\] Agent execution successful with usage:\s*(\{.*\})")
TIME = re.compile(r"(\d{4})[/-](\d+)[/-](\d+) (\d+):(\d+):(\d+)")


def codebuddy_files():
    local = setting("LOCALAPPDATA", HOME / "AppData/Local")
    plugin = "logs/*/window*/exthost/Tencent-Cloud.coding-copilot/**/*.log"
    return [f"{HOME}/.codebuddy/projects/**/*.jsonl",
            *(f"{local}/CodeBuddyExtension/Logs/{app}/**/*.log" for app in ("CodeBuddyIDE", "VSCode")),
            *(f"{app_support(app)}/{plugin}" for app in ("Code", "CodeBuddy CN"))]


def workbuddy_files():
    return [f"{HOME}/{root}/projects/**/*.jsonl" for root in (".workbuddy", ".workbuddy-ai")]


def split(u):
    """[fresh input, output, cache read, cache write]. Output already includes the thinking tokens.

    The counts are passed on in the words of whoever served the model. One reply can hold several, and those that do not
    apply are 0.
    """
    def most(*names):
        return max(u.get(n) or 0 for n in names)

    read = max(most("cache_read_input_tokens", "cacheReadInputTokens", "cacheTokens", "prompt_cache_hit_tokens"),
               (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    write = most("cache_creation_input_tokens", "cacheCreationInputTokens", "cachedWriteTokens", "prompt_cache_write_tokens")
    fresh = most("prompt_tokens", "input_tokens", "inputTokens")
    output = most("completion_tokens", "output_tokens", "outputTokens")
    if u.get("cachedMissTokens") is not None:
        fresh = u["cachedMissTokens"]
    # OpenAI's spelling, or a total of just input and output, means the input includes the cache.
    elif "prompt_tokens" in u or u.get("total_tokens", u.get("totalTokens")) == fresh + output:
        fresh = max(fresh - read - write, 0)
    return [fresh, output, read, write]


def request(key, when, model, tokens, pos):
    return row(key, when, maker(model, "tencent"), model, tokens, pos=pos)


def transcript(path, tool):
    out, calls = session([]), {}
    for pos, d in enumerate(json_lines(path)):
        out["id"] = out["id"] or d.get("sessionId")
        out["cwd"] = out["cwd"] or d.get("cwd")
        kind, role = d.get("type"), d.get("role")
        if kind == "message" and role == "user":
            out["prompt"] = out["prompt"] or prompt_text(d.get("content"))
        data, m = d.get("providerData") or {}, d.get("message") or {}
        mid = data.get("messageId")
        # Some requests have no reply, only these rows. Without an id they could repeat one.
        reply = (kind == "function_call" or (kind == "message" and role == "assistant")
                 or (kind in ("reasoning", "model-usage") and mid))
        u = m.get("usage") or data.get("rawUsage") or data.get("usage")
        if not reply or not u or d.get("status") not in (None, "completed") or not any(tokens := split(u)):
            continue
        # One request is written on several rows. Its steps can share a message id.
        key = (d.get("sessionId") or path, data.get("conversationRequestId"),
               mid or data.get("traceId") or d.get("id") or pos, data.get("stepSeq"))
        # WorkBuddy copies history into new sessions, keeping time and ids.
        if tool == "workbuddy" and mid and d.get("id") and d.get("timestamp"):
            key = d["timestamp"], mid, d["id"]
        if old := calls.get(key):  # The first rows can lack some of the counts.
            tokens = [max(a, b) for a, b in zip(old[6], tokens)]
        model = data.get("model") or data.get("requestModelId") or m.get("model") or tool
        calls[key] = request(key, epoch(d.get("timestamp")) or os.path.getmtime(path), model, tokens, pos)
    out["rows"] = list(calls.values())
    return out


def extension_log(path):
    out, models = session([]), {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for pos, line in enumerate(fh):
            if m := PREPARED.search(line):
                name = m[2].strip()
                inner = re.search(r"\(([^()]+)\)[^()]*$", name)
                models[m[1]] = inner[1].strip() if inner else name
            elif m := USED.search(line):
                try:
                    tokens = split(json.loads(m[2]))
                except ValueError:
                    continue
                stamp = TIME.search(line)
                when = datetime(*map(int, stamp.groups())).timestamp() if stamp else os.path.getmtime(path)
                if any(tokens):
                    # Several log files can hold the same lines.
                    out["rows"].append(request(("log", m[1], int(when), *tokens), when,
                                               models.pop(m[1], "codebuddy"), tokens, pos))
    return out


READERS = [
    Reader("CodeBuddy", codebuddy_files,
           lambda path: [extension_log(path) if path.endswith(".log") else transcript(path, "codebuddy")]),
    Reader("WorkBuddy", workbuddy_files, lambda path: [transcript(path, "workbuddy")]),
]
