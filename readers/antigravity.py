"""Antigravity IDE and CLI. Format from tokscale and ccusage (MIT)."""
import glob
import os
import re
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlparse

from common import HOME, columns, database, epoch, folder, json_lines, maker

from .common import Reader, row, session

APPS = ("antigravity", "antigravity-cli", "antigravity-ide", "antigravity-insiders", "antigravity-acp", "antigravity-backup")
# Antigravity's numbers for models. From 1000 on they are its MODEL_PLACEHOLDER_M0, M1 and so on.
NUMBERS = {
    246: "gemini-2.5-pro",
    **dict.fromkeys((312, 313, 329), "gemini-2.5-flash"),
    330: "gemini-2.5-flash-lite",
    **dict.fromkeys((281, 282), "claude-sonnet-4"),
    **dict.fromkeys((290, 291), "claude-opus-4"),
    **dict.fromkeys((333, 334), "claude-sonnet-4-5"),
    **dict.fromkeys((340, 341), "claude-haiku-4-5"),
    342: "gpt-oss-120b",
    1026: "claude-opus-4-6",
    1035: "claude-sonnet-4-6",
    1402: "claude-opus-5-5",
    1050: "gemini-3.1-flash-lite",
    **dict.fromkeys((1018, 1047, 1084), "gemini-3-flash-preview"),
    **dict.fromkeys((1016, 1036, 1037), "gemini-3.1-pro-preview"),
    **dict.fromkeys((1020, 1132, 1133, 1187), "gemini-3.5-flash"),
    **dict.fromkeys((1071, 1072, 1073), "gemini-3.6-flash"),
    **dict.fromkeys((1298, 1299, 1300), "gemini-3.7-flash"),
    **dict.fromkeys((1318, 1319, 1320), "gemini-3.8-flash"),
    **dict.fromkeys((1417, 1418, 1419, 1668, 1681), "gemini-4-argon"),
    **dict.fromkeys((1427, 1437, 1438, 1667), "gemini-4-carbon"),
    **dict.fromkeys((1525, 1526, 1527, 1528, 1669), "gemini-4-hydrogen"),
    **dict.fromkeys((1532, 1533, 1534, 1535, 1537), "gemini-4-neon"),
}
# Its internal names, for logs without the number.
NAMES = {
    **dict.fromkeys(("gemini-3-flash-a", "gemini-3-flash-b", "gemini-3-flash-agent"), "gemini-3.5-flash"),
    **dict.fromkeys(("gemini-pro-default", "gemini-pro-agent"), "gemini-3.1-pro-preview"),
    **dict.fromkeys(("gemini-pro-orchestrator-argon", "gemini-pro-orchestrator-g1-pro"), "gemini-4-argon"),
    "gemini-pro-orchestrator": "gemini-4-carbon",
    "gemini-pro-orchestrator-neon": "gemini-4-neon",
    "gemini-flash-worker-agy": "gemini-4-hydrogen",
}
TIER = re.compile(r"(-tiered)?-(extra-low|low|medium|high|thinking)$")  # Reasoning tiers share a price.
ROUTER = "gemini-default"  # Names the router that took the request, not the model that answered.


def files():
    # GEMINI_CLI_HOME stands in for the home folder, so .gemini is inside it.
    roots = {folder("GEMINI_CLI_HOME", "~") / ".gemini", HOME / ".gemini"}
    return [f"{glob.escape(str(root))}/{app}/{tail}" for root in roots for app in APPS
            for tail in ("conversations/*.db", "brain/*/.system_generated/logs/transcript.jsonl")]


def price_name(model):
    return NAMES.get(model) or TIER.sub("", model)


def varint(buf, i):
    value = shift = 0
    while True:
        byte = buf[i]
        value |= (byte & 0x7F) << shift
        i += 1
        shift += 7
        if byte < 0x80:
            return value, i


def fields(buf):
    """The (number, value) pairs of a protobuf message. The databases hold no schema."""
    i = 0
    while i < len(buf or b""):
        key, i = varint(buf, i)
        wire = key & 7
        if wire == 0:
            value, i = varint(buf, i)
        else:
            if wire == 2:
                size, i = varint(buf, i)
            else:
                size = 8 if wire == 1 else 4
            value, i = buf[i:i + size], i + size
        yield key >> 3, value


def proto(buf):
    """The first value of each field."""
    out = {}
    for number, value in fields(buf):
        out.setdefault(number, value)
    return out


def text(value):
    return value.decode("utf-8", "replace").strip() if value else ""


def stamp(value):
    t = proto(value)
    return t.get(1, 0) + t.get(2, 0) / 1e9 or None


def count(usage):
    """[fresh input, output, cache read, cache write]. Field 3 is all output, 9 its thinking and 10 its reply."""
    return [usage.get(2, 0), max(usage.get(3, 0), usage.get(9, 0) + usage.get(10, 0)), usage.get(5, 0), usage.get(4, 0)]


def attempts(data, final_field, tries_field):
    """The usage of a request and of its earlier tries, which are also billed. The list of tries repeats the final one."""
    final, tries = {}, []
    for number, value in fields(data):
        if number == final_field:
            final = proto(value)
        elif number == tries_field:
            tries.append(proto(proto(value).get(2)))
    if final in tries:
        tries.remove(final)
    return [final, *tries]


def read_db(path):
    """The generations as (index, chat), the steps as (type, metadata) and the data about the whole conversation."""
    with closing(database(path)) as db:
        gens = steps = []
        about = None
        if columns(db, "gen_metadata"):
            gens = [(g["idx"], proto(g["data"]).get(1))
                    for g in db.execute("select idx, data from gen_metadata order by idx")]
        if columns(db, "steps"):
            steps = [tuple(s) for s in db.execute("select step_type, metadata from steps where metadata is not null")]
        if columns(db, "trajectory_metadata_blob"):
            about = db.execute("select data from trajectory_metadata_blob").fetchone()
    return gens, steps, proto(about["data"]) if about else {}


def parse_db(path):
    gens, steps, about = read_db(path)
    sid = Path(path).stem
    started = stamp(about.get(2)) or os.path.getmtime(path)
    times, compactions = {}, []
    for kind, data in steps:
        step = proto(data)
        when = stamp(step.get(1)) or started
        # Compacting a conversation is a request that only its step logs. Other steps repeat a generation's response id.
        for usage in attempts(data, 9, 28):
            if usage.get(11):
                times[usage[11]] = when
                compactions.append((None, when, "", usage))
        if kind == 15 and 20 in step:  # A reply. Field 20 says which generation made it. Protobuf leaves out a 0.
            times[proto(step[20]).get(3, 0)] = when
    requests, names = [], {}
    for idx, data in gens:
        chat = proto(data)
        name = text(chat.get(19))
        usages = attempts(data, 4, 17)
        when = stamp(proto(chat.get(9)).get(4)) or times.get(usages[0].get(11)) or times.get(idx) or started
        for n, usage in enumerate(usages):
            requests.append(((sid, idx, n), when, name, usage))
            if name and name != ROUTER:
                names.setdefault(usage.get(1), price_name(name))
    rows, model = {}, "unknown"
    for pos, (place, when, name, usage) in enumerate(requests + compactions):
        key = text(usage.get(11)) or place
        tokens = count(usage)
        if key in rows or not any(tokens):
            continue
        number = usage.get(1)
        own = price_name(name) if name != ROUTER else None
        model = NUMBERS.get(number) or own or names.get(number) or name or model  # Else the same as the one before.
        rows[key] = row(key, when, maker(model, "antigravity"), model, tokens, pos=pos)
    uri = text(proto(about.get(1)).get(1))
    # The address of a Windows folder is file:///C:/work.
    cwd = re.sub(r"^/(?=[A-Za-z]:)", "", unquote(urlparse(uri).path)) if uri.startswith("file:") else None
    return [session(list(rows.values()), id=sid, cwd=cwd)]


def database_of(path):
    """The database with the same conversation as a transcript."""
    log = Path(path)
    return log.parents[4] / "conversations" / f"{log.parents[2].name}.db"


def parse_transcript(path):
    stored = database_of(path)
    if stored.exists() and any(one["rows"] for one in parse_db(stored)):
        return []
    sid = Path(path).parents[2].name
    out = session([], id=sid)
    model, changed = "unknown", os.path.getmtime(path)
    for pos, d in enumerate(json_lines(path)):
        if d.get("type") != "PLANNER_RESPONSE":
            continue
        model = price_name(d.get("model") or model)
        # output_tokens includes thinking, response_output_tokens does not.
        reply, made = d.get("response_output_tokens"), d.get("output_tokens") or 0
        if reply is not None:
            made = reply + (d.get("thinking_output_tokens") or 0)
        write = d.get("cache_write_tokens") or d.get("cache_creation_tokens") or 0
        tokens = [d.get("input_tokens") or 0, made, d.get("cache_read_tokens") or 0, write]
        if any(tokens):
            out["rows"].append(row((sid, d.get("step_index", f"line {pos}")), epoch(d.get("created_at")) or changed,
                                   maker(model, "antigravity"), model, tokens, pos=pos))
    return [out]


def parse(path):
    return parse_db(path) if path.endswith(".db") else parse_transcript(path)


def beside(path):
    return [] if path.endswith(".db") else [database_of(path)]


READERS = [Reader("Antigravity", files, parse, beside)]
