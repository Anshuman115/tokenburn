"""Omnigent. Format from agentsview (MIT) and Omnigent's own source. chat.db also holds login secrets, so only the columns
below are read."""
import json
from contextlib import closing

from common import columns, database, epoch, folder

from .codex import zstd  # Without it, usage that Omnigent has compressed is missing.
from .common import Reader, row, session

FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
# These sessions run another tool in its normal home. That tool's own log is counted already.
MIRRORED = ("claude-code-native-ui", "kiro-native-ui", "devin-native-ui")


def files():
    return [f"{folder('OMNIGENT_DIR', '~/.omnigent')}/chat.db"]


def unpack(raw):
    """Plain text, or a zero byte, a codec byte (0 none, 1 zstd) and the text."""
    if not raw or raw[0]:
        return raw
    if raw[1] == 0:
        return raw[2:]
    return zstd.decompress(raw[2:]) if zstd else None


def split_cost(by_model, total):
    """Dollars per model. Models without their own cost share the rest of the total, by their tokens."""
    costs = {name: u.get("total_cost_usd") for name, u in by_model.items()}
    weights = {name: (u.get("input_tokens") or 0) + (u.get("output_tokens") or 0)
               for name, u in by_model.items() if costs[name] is None}
    if total is not None and weights:
        left = max(total - sum(c for c in costs.values() if c is not None), 0)
        whole = sum(weights.values())
        for name, weight in weights.items():
            costs[name] = left * weight / whole if whole else left / len(weights)
    return costs


def conversations(db):
    """The sessions with a usage. Older versions lack some of the tables and columns."""
    if "session_usage" not in columns(db, "omnigent_conversation_metadata"):
        return []
    # A sub-agent without a folder of its own works in its root conversation's.
    fields = """c.id, c.created_at, c.title, COALESCE(NULLIF(m.workspace, ''), r.workspace) AS workspace,
        CAST(m.session_usage AS BLOB) AS usage"""
    joins = """JOIN omnigent_conversation_metadata m ON m.workspace_id = c.workspace_id AND m.id = c.id
        LEFT JOIN omnigent_conversation_metadata r ON r.workspace_id = c.workspace_id AND r.id = c.root_conversation_id"""
    if "session_overrides" in columns(db, "conversations"):
        fields += ", c.session_overrides"
    if columns(db, "agent_configuration"):
        fields += ", a.model_override"
        joins += " LEFT JOIN agent_configuration a ON a.workspace_id = c.workspace_id AND a.conversation_id = c.id"
    if columns(db, "conversation_labels"):
        fields += ", l.value AS wrapper"
        joins += """ LEFT JOIN conversation_labels l ON l.workspace_id = c.workspace_id AND l.conversation_id = c.id
            AND l.key = 'omnigent.wrapper'"""
    return [dict(r) for r in db.execute(f"SELECT {fields} FROM conversations c {joins}")]


def parse(path):
    with closing(database(path)) as db:
        found = conversations(db)
    out = []
    for c in found:
        text = unpack(c["usage"])
        if not text or c.get("wrapper") in MIRRORED:
            continue
        try:
            u = json.loads(text)
            override = json.loads(c.get("session_overrides") or "{}").get("model_override")
        except ValueError:
            continue
        by_model = u.get("by_model") or {override or c.get("model_override") or "unknown": u}
        costs = split_cost(by_model, u.get("total_cost_usd"))
        key = c["id"].hex() if isinstance(c["id"], bytes) else c["id"]
        rows = []
        for model, used in by_model.items():
            tokens, cost = [used.get(k) or 0 for k in FIELDS], costs[model]
            if any(tokens) or cost:
                rows.append(row((key, model), epoch(c["created_at"]), None, model, tokens,
                                None if cost is None else [0, cost, 0, 0]))
        out.append(session(rows, key, c["workspace"], c["title"] or ""))
    return out


READERS = [Reader("Omnigent", files, parse)]
