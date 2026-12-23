"""OpenCode and its forks: MiMoCode, Kilo CLI, IcodeMate. Format from ccusage, tokscale and agentsview (MIT)."""
import glob
import json
from contextlib import closing

from common import HOME, clean, columns, database, epoch, folder, maker, setting

from .claude import parse as claude_parse
from .common import Reader, row, session


def data_dir(app):
    return folder("XDG_DATA_HOME", "~/.local/share") / app


def patterns(app, *dbs):
    root = glob.escape(str(data_dir(app)))
    return [f"{root}/{db}" for db in dbs] + [f"{root}/storage/message/*/*.json"]


def opencode_files():
    out = patterns("opencode", "opencode.db", "opencode-*.db")
    if extra := setting("OPENCODE_DB"):  # OpenCode's own variable, absolute or relative to its data folder.
        out.append(glob.escape(str(data_dir("opencode") / extra)))
    return out


def icodemate_files():
    cli = glob.escape(str(HOME / ".icodemate/cli/projects"))
    return patterns("icodemate", "icodemate.db") + [f"{cli}/**/*.jsonl"]


def request(data, reasoning_apart, cost):
    """The row of one assistant message, or None. reasoning_apart: tokens.output is known to leave reasoning out."""
    model = data.get("model") or {}
    name = model.get("id") or model.get("modelID") or data.get("modelID")
    provider = model.get("providerID") or data.get("providerID")
    tokens, time = data.get("tokens"), data.get("time") or {}
    # claude-agent turns are also in Claude Code's own transcript.
    if not tokens or not name or not time.get("created") or provider == "claude-agent":
        return None
    cache = tokens.get("cache") or {}
    new, output, thought, read, write = (max(v or 0, 0) for v in (
        tokens.get("input"), tokens.get("output"), tokens.get("reasoning"), cache.get("read"), cache.get("write")))
    if not (new or output or thought or read or write):
        return None
    # Older builds counted reasoning inside output. Their total shows which one wrote the message.
    apart = reasoning_apart or tokens.get("total") == new + output + thought + read + write
    # A logged cost of 0 means the tool had no price for the model, or a subscription paid.
    # Forked sessions copy messages under new ids, so the key is the content.
    return row((time["created"], time.get("completed"), name, provider, new, output, thought, read, write),
               epoch(time["created"]), provider, name, [new, output + thought * apart, read, write],
               [0, cost, 0, 0] if cost and cost > 0 else None)


def parse_db(path, fork):
    sessions = {}

    def add(sid, data, reasoning_apart, cost):
        if found := request(data, reasoning_apart, cost):
            if sid not in sessions:
                sessions[sid] = session([], id=sid)
            sessions[sid]["rows"].append(found)

    with closing(database(path)) as db:
        steps = None
        # Kilo adds subagents' cost, and MiMoCode candidates' cost, to the message. Its own steps do not include them.
        if fork and columns(db, "part"):
            steps = dict(db.execute(
                "SELECT message_id, SUM(json_extract(data, '$.cost')) FROM part "
                "WHERE json_extract(data, '$.type') = 'step-finish' GROUP BY message_id"))
        moved = set()
        if columns(db, "session_message"):
            for r in map(dict, db.execute("SELECT * FROM session_message WHERE type IN ('assistant', 'compaction')")):
                data = json.loads(r["data"])
                moved.add(r["id"])
                if r["type"] == "compaction" and data.get("status") != "completed":
                    continue
                data.setdefault("time", {"created": r.get("time_created")})
                add(r["session_id"], data, True, data.get("cost"))
        if columns(db, "message"):
            for r in db.execute("SELECT id, session_id, data FROM message"):
                data = json.loads(r["data"])
                if data.get("role") == "assistant" and r["id"] not in moved:
                    add(r["session_id"], data, fork == "mimo",
                        data.get("cost") if steps is None else steps.get(r["id"]))
        for table in ("session", "session_v2"):
            if columns(db, table):
                for r in map(dict, db.execute(f"SELECT * FROM {table}")):
                    if found := sessions.get(r["id"]):
                        found["cwd"], found["title"] = r.get("directory"), clean(r.get("title"))
    return list(sessions.values())


def parser(fork=None):
    def parse(path):
        if path.endswith(".jsonl"):  # IcodeMate's terminal CLI writes Claude Code's format.
            [out] = claude_parse(path)
            out["rows"] = [(*r[:3], maker(r[4]), *r[4:]) for r in out["rows"]]
            return [out]
        if not path.endswith(".json"):
            return parse_db(path, fork)
        with open(path, "rb") as fh:
            data = json.load(fh)
        found = data.get("role") == "assistant" and request(data, fork == "mimo", data.get("cost"))
        return [session([found], id=data.get("sessionID"), cwd=(data.get("path") or {}).get("root"))] if found else []

    return parse


READERS = [
    Reader("OpenCode", opencode_files, parser()),
    Reader("MiMoCode", lambda: patterns("mimocode", "mimocode.db", "mimocode-*.db"), parser("mimo")),
    Reader("Kilo CLI", lambda: patterns("kilo", "kilo.db"), parser("kilo")),
    Reader("IcodeMate", icodemate_files, parser()),
]
