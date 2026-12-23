"""jcode. Format from tokscale and jcode's own source (MIT)."""
import json
from pathlib import Path

from common import clean, epoch, folder, json_lines, maker

from .common import Reader, prompt_text, row, session

# jcode's names for its sign-ins. It adds "@" and a label to one that is not the first of its kind.
PROVIDERS = {"claude": "anthropic", "claude-oauth": "anthropic", "anthropic-api-key": "anthropic",
             "openai-oauth": "openai-codex", "openai-api-key": "openai", "gemini": "google"}


def files():
    return [f"{folder('JCODE_HOME', '~/.jcode')}/sessions/session_*.json"]


def journal(path):
    """Messages since the last snapshot."""
    return Path(path).with_suffix(".journal.jsonl")


def split(u):
    """[fresh input, output, cache read, cache write]. Output already includes reasoning."""
    fresh, read, write = u["input_tokens"], u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
    if u.get("prompt_tokens") is not None:  # The whole prompt, whatever input_tokens means for this provider.
        fresh = max(u["prompt_tokens"] - read - write, 0)
    # Older logs: without a cache write count this is an OpenAI style input, which includes the cache reads.
    elif u.get("cache_creation_input_tokens") is None and read <= fresh:
        fresh -= read
    return [fresh, u["output_tokens"], read, write]


def parse(path):
    head = json.loads(Path(path).read_bytes())
    batches = [(head, head.get("messages") or [])]
    if (later := journal(path)).exists():
        batches += [(d.get("meta") or {}, d.get("append_messages") or []) for d in json_lines(later)]
    out = session([], head["id"], head.get("working_dir"), title=clean(head.get("title")))
    model, provider, calls = None, None, {}
    for pos, (meta, messages) in enumerate(batches):
        model, provider = meta.get("model") or model, meta.get("provider_key") or provider
        sign_in = (provider or maker(model or "")).split("@")[0]
        for i, m in enumerate(messages):
            if m.get("role") == "user":
                out["prompt"] = out["prompt"] or prompt_text(m.get("content"))
            u = m.get("token_usage")
            if not u:
                continue
            tokens = split(u)
            nanos = None if u.get("partial") or u.get("unpriced") else u.get("metered_cost_nanos")
            if any(tokens):  # The journal's copy of a message replaces the snapshot's.
                key = out["id"], m.get("id") or (pos, i)
                calls[key] = row(key, epoch(m["timestamp"]), PROVIDERS.get(sign_in, sign_in), model, tokens,
                                 None if nanos is None else [0, nanos / 1e9, 0, 0], pos=pos)
    out["rows"] = list(calls.values())
    return [out]


READERS = [Reader("jcode", files, parse, lambda path: [journal(path)])]
