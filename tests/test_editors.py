import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from readers import antigravity, augment, cline, cursor, trae

MODULES = (cline, cursor, augment, trae, antigravity)
READ = {reader.name: reader.parse for module in MODULES for reader in module.READERS}
BESIDE = {reader.name: reader.beside for module in MODULES for reader in module.READERS}


def read(name, path):
    return [r for one in READ[name](str(path)) for r in one["rows"]]


def rows(name, path):
    """(provider, model, tokens, cost) of every row."""
    return [(r[3], r[4], r[6], r[7]) for r in read(name, path)]


def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def message(*fields):
    """A protobuf message from (number, int or bytes) pairs."""
    return b"".join(varint(n << 3) + varint(v) if isinstance(v, int) else varint(n << 3 | 2) + varint(len(v)) + v
                    for n, v in fields)


class Editors(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return path

    def lines(self, name, values):
        return self.write(name, "".join(json.dumps(v) + "\n" for v in values))

    def sql(self, name, script, query, values):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.executescript(script)
        db.executemany(query, values)
        db.commit()
        db.close()
        return path

    def task(self, ts, folder="t1", kinds=("api_req_started",), **usage):
        self.write(f"tasks/{folder}/api_conversation_history.json",
                   "<environment_details><model>claude-sonnet-4</model></environment_details>")
        return self.write(f"tasks/{folder}/ui_messages.json", [
            {"type": "say", "say": kind, "ts": ts + i if ts else None, "text": json.dumps(usage)}
            for i, kind in enumerate(kinds)])

    def test_cline_input_excludes_cache_but_roo_and_kilo_include_it(self):
        usage = {"tokensIn": 100, "tokensOut": 25, "cacheReads": 10, "cacheWrites": 20, "cost": 0.002}
        path = self.task(1_771_000_000_000, **usage)
        for name in ("Cline", "IBM Bob"):
            self.assertEqual(rows(name, path),
                             [("anthropic", "claude-sonnet-4", [100, 25, 10, 20], [0, 0.002, 0, 0])])
        for name in ("Roo Code", "Kilo Code"):
            self.assertEqual(rows(name, path)[0][2], [70, 25, 10, 20])
        # A copied task repeats the request.
        self.assertEqual(read("Cline", path)[0][0], read("Cline", self.task(1_771_000_000_000, "t2", **usage))[0][0])

    def test_cline_counts_subagents_and_removed_requests(self):
        kinds = ("api_req_started", "subagent_usage", "deleted_api_reqs", "api_req_finished")
        path = self.task(1_771_000_000_000, kinds=kinds, tokensIn=100, tokensOut=25, cost=0.002)
        self.assertEqual(rows("Cline", path), [("anthropic", "claude-sonnet-4", [100, 25, 0, 0], [0, 0.002, 0, 0])] * 3)
        self.assertEqual(len({r[0] for r in read("Cline", path)}), 3)

    def test_cline_skips_requests_without_a_time(self):
        self.assertEqual(rows("Cline", self.task(None, tokensIn=100, tokensOut=25)), [])
        log = self.write("s/s.messages.json", {"messages": [{"role": "assistant", "metrics": {"inputTokens": 5}}]})
        self.assertEqual(rows("Cline", log), [])

    def test_roo_rows_that_cannot_include_cache(self):
        old = self.task(1_700_000_000_000, tokensIn=100, tokensOut=25, cacheReads=10, cacheWrites=20,
                        apiProtocol="bedrock/anthropic")
        self.assertEqual(rows("Roo Code", old)[0][::2], ("bedrock", [100, 25, 10, 20]))
        small = self.task(1_771_000_000_000, "t2", tokensIn=3, tokensOut=25, cacheReads=900)
        self.assertEqual(rows("Roo Code", small)[0][2:], ([3, 25, 900, 0], None))

    def cli(self, sid, provider, *usage, **manifest):
        self.write(f"{sid}/{sid}.json", {"provider": provider, "model": "gpt-5", **manifest})
        return self.write(f"{sid}/{sid}.messages.json", {"sessionId": sid, "messages": [
            {"id": f"m{i}", "role": "assistant", "ts": 1_771_000_000_000 + i,
             "metrics": dict(zip(("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens"), u))}
            for i, u in enumerate(usage)]})

    def test_cline_cli_input_includes_cache_unless_the_provider_shows_otherwise(self):
        path = self.cli("s", "openai-native", (100, 5, 60, 10), (0, 0),
                        metadata={"usage": {"inputTokens": 999, "outputTokens": 9}})
        self.assertEqual(rows("Cline", path), [("openai", "gpt-5", [30, 5, 60, 10], None)])
        path = self.cli("a", "anthropic", (2, 5, 0, 500), (900, 6, 500, 0))
        self.assertEqual([r[2] for r in rows("Cline", path)], [[2, 5, 0, 500], [900, 6, 500, 0]])
        # Two models of one provider can log input in different ways.
        doc = json.loads(path.read_text())
        doc["messages"][1]["modelInfo"] = {"id": "glm-5", "provider": "anthropic"}
        path.write_text(json.dumps(doc))
        self.assertEqual([r[2] for r in rows("Cline", path)], [[2, 5, 0, 500], [400, 6, 500, 0]])
        # A fork copies messages under a new session id.
        fork = self.cli("f", "anthropic", (2, 5, 0, 500))
        self.assertEqual(read("Cline", path)[0][0], read("Cline", fork)[0][0])

    def test_cline_cli_session_total_and_teammate_log(self):
        path = self.cli("s", "openai", metadata={"usage": {"inputTokens": 50, "outputTokens": 9, "totalCost": 0.5}},
                        started_at="2026-05-01T10:00:00Z", cwd="/work/app")
        self.assertEqual(rows("Cline", path), [("openai", "gpt-5", [50, 9, 0, 0], [0, 0.5, 0, 0])])
        mate = self.write("s/s__teammate.messages.json", {"sessionId": "s__teammate", "messages": []})
        [one] = READ["Cline"](str(mate))
        self.assertEqual((one["cwd"], one["rows"]), ("/work/app", []))
        self.assertEqual(BESIDE["Cline"](str(mate)), [self.root / "s/s__teammate.json", self.root / "s/s.json"])

    def test_cline_leaves_imported_use_to_the_tool_it_came_from(self):
        path = self.cli("s", "anthropic", (10, 5), (20, 5), (30, 5), metadata={
            "importedFrom": {"tool": "claude-code", "importedAt": 1_771_000_000_001}, "usage": {"inputTokens": 60}})
        self.assertEqual([r[2] for r in rows("Cline", path)], [[30, 5, 0, 0]])

    def test_cline_continued_old_task_does_not_repeat_its_total(self):
        def reply(i, used):
            return {"id": f"m{i}", "role": "assistant", "ts": 1_771_000_000_000 + i, "metrics": {"inputTokens": used}}

        warning = "Warning: this is a legacy conversation, which means tool names may have changed. Use the new names."
        old = [{"role": "user", "content": '<user_input mode="act">fix it</user_input>'}, reply(1, 90_000),
               {"role": "user", "content": [{"type": "text", "text": warning}]}]
        self.write("s/s.json", {"provider": "openai", "model": "gpt-5", "started_at": "2026-05-01T10:00:00Z",
                                "metadata": {"usage": {"inputTokens": 90_000}}})
        path = self.write("s/s.messages.json", {"messages": [*old, reply(2, 50)]})
        self.assertEqual([r[2] for r in rows("Cline", path)], [[50, 0, 0, 0]])
        self.assertEqual(READ["Cline"](str(path))[0]["prompt"], "fix it")
        self.assertEqual(rows("Cline", self.write("s/s.messages.json", {"messages": old})), [])

    def test_cursor_counts_only_logged_tokens(self):
        chat, fork = ("0" * 8 + "-1111-2222-3333-" + c * 12 for c in "45")

        def bubble(composer, i, kind, made_in, made_out, model=None):
            value = {"bubbleId": f"b{i}", "type": kind, "createdAt": f"2026-05-01T10:00:0{i}.000Z", "text": "fix it",
                     "tokenCount": {"inputTokens": made_in, "outputTokens": made_out},
                     **({"modelInfo": {"modelName": model}} if model else {})}
            return f"bubbleId:{composer}:b{i}", json.dumps(value).encode()

        path = self.sql("state.vscdb", "create table cursorDiskKV (key text primary key, value blob)",
                        "insert into cursorDiskKV values (?, ?)",
                        [bubble(chat, 1, 1, 0, 0), bubble(chat, 2, 2, 1200, 300, "claude-4.5-sonnet-thinking"),
                         bubble(chat, 3, 2, 0, 0), bubble(fork, 2, 2, 1200, 300, "claude-4.5-sonnet-thinking")])
        expected = ("anthropic", "claude-sonnet-4-5", [1200, 300, 0, 0], None)
        self.assertEqual(rows("Cursor", path), [expected, expected])
        self.assertEqual(len({r[0] for r in read("Cursor", path)}), 1)

    def test_augment_takes_the_last_count_of_completed_turns(self):
        def node(*n):
            return {"token_usage": dict(zip(augment.FIELDS, n))}

        def turn(done, *nodes):
            return {"completed": done, "finishedAt": "2026-07-20T13:33:00.000Z",
                    "exchange": {"model_id": "gpt-5-4", "request_id": str(done), "response_nodes": list(nodes)}}

        path = self.write("a.json", {"sessionId": "s1", "chatHistory": [
            "bad-turn", turn(True, node(100, 10, 50, 0), node(250, 40, 75, 5)), turn(False, node(1, 1, 1, 1))]})
        self.assertEqual(rows("Augment", path), [("openai", "gpt-5.4", [250, 40, 75, 5], None)])

    def rollout(self, *events, **meta):
        lines = [("session_meta", {"id": "t", "model_provider": "trae", **meta}), ("turn_context", {"model": "gpt-5"}),
                 *events]
        return self.lines("rollout.jsonl", [{"timestamp": "2026-05-01T10:00:00Z", "type": kind, "payload": p}
                                            for kind, p in lines])

    def test_traex_uses_records_only_without_token_count(self):
        usage = {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 7}
        record = ("token_usage_record", {"thread_id": "t", "response_id": "r", "usage": usage})
        replayed = ("token_usage_record", {"thread_id": "parent", "response_id": "p", "usage": usage})
        typed = ("history_mutation", {"items": [{"role": "user", "content": [{"text": "Inspect the parser."}]}]})
        count = ("event_msg", {"type": "token_count",
                               "info": {"total_token_usage": usage, "last_token_usage": usage}})
        expected = [("trae", "gpt-5", [60, 7, 40, 0], None)]
        path = self.rollout(typed, record, replayed, ("compacted", {"compaction_response_id": "r"}))
        self.assertEqual(rows("TraeX", path), expected)
        self.assertEqual(READ["TraeX"](str(path))[0]["prompt"], "Inspect the parser.")
        self.assertEqual(rows("TraeX", self.rollout(record, count)), expected)

    def test_traex_cache_writes_and_forks(self):
        usage = {"input_tokens": 100, "cached_input_tokens": 40, "cache_write_input_tokens": 25, "output_tokens": 7}
        record = ("token_usage_record", {"thread_id": "t", "response_id": "r", "usage": usage})
        path = self.rollout(record, forked_from_id="parent")
        self.assertEqual(rows("TraeX", path), [("trae", "gpt-5", [35, 7, 40, 25], None)])
        [one] = READ["TraeX"](str(path))
        self.assertEqual((one["thread"], one["parent"]), ("t", "parent"))

    def test_trae_cli_counts_the_innermost_span_once(self):
        def span(name, parent, **usage):
            return {"traceID": "t", "spanID": name, "operationName": "GPT-5.4 #2", "startTime": 1778847748052000,
                    "references": [{"refType": "CHILD_OF", "spanID": parent}],
                    "tags": [{"key": f"usage.{k}_tokens", "value": v} for k, v in usage.items()]}

        usage = {"input": 1000, "output": 120, "cache_read": 600, "total": 1120}
        path = self.lines("s/traces.jsonl", [span("leaf", "real", reasoning=20, **usage), span("real", "call", **usage),
                                             span("call", "prompt", **usage), span("prompt", None)])
        self.assertEqual(rows("Trae CLI", path), [("trae", "gpt-5.4", [400, 120, 600, 0], None)])
        self.assertAlmostEqual(read("Trae CLI", path)[0][2], 1778847748.052)
        self.assertEqual(BESIDE["Trae CLI"](str(path)), [self.root / "s/session.json"])
        own_parent = self.lines("s/traces.jsonl", [span("loop", "loop", **usage)])
        self.assertEqual(len(rows("Trae CLI", own_parent)), 1)

    def antigravity_db(self, name, gens, steps):
        path = self.sql(f"antigravity-cli/conversations/{name}.db",
                        "create table gen_metadata (idx integer, data blob);"
                        "create table steps (step_type integer, metadata blob)",
                        "insert into gen_metadata values (?, ?)", list(enumerate(gens)))
        with sqlite3.connect(path) as db:
            db.executemany("insert into steps values (?, ?)", steps)
        db.close()
        return path

    def test_antigravity_counts_compaction_and_retries(self):
        def usage(response, fresh, number=1999):
            return message((1, number), (2, fresh), (3, 10), (11, response))

        def tried(response, fresh):
            return message((2, usage(response, fresh)))

        when = (1, message((1, 1_771_000_100)))
        gen = message((1, message((4, usage(b"r1", 500)), (17, tried(b"r0", 400)), (17, tried(b"r1", 500)),
                                  (19, b"gemini-9-low"))))
        path = self.antigravity_db("c", [gen], [(15, message(when, (9, usage(b"r1", 500)))),
                                                (23, message(when, (9, usage(b"r2", 7000)))),
                                                (23, message(when, (9, usage(b"r3", 8000, 1537))))])
        self.assertEqual({r[0]: (r[4], r[6][0]) for r in read("Antigravity", path)}, {
            "r1": ("gemini-9", 500), "r0": ("gemini-9", 400), "r2": ("gemini-9", 7000), "r3": ("gemini-4-neon", 8000)})
        self.assertEqual({r[2] for r in read("Antigravity", path)}, {1_771_000_100})

    def test_antigravity_database_and_its_transcript_count_once(self):
        def gen(response, *model):
            usage = message((1, 1537), (2, 500), (3, 340), (5, 16000), (9, 40), (10, 300), (11, response))
            return message((1, message((4, usage), *model, (21, b"Orchestrator (Neon)"))))

        # One step is found by response id, the other by its position.
        path = self.antigravity_db("c", [gen(b"r1", (19, b"gemini-default")), gen(b"r2"), gen(b"r2")], [
            (15, message((1, message((1, 1_771_000_100))), (9, message((11, b"r1"))))),
            (15, message((1, message((1, 1_771_000_200))), (20, message((3, 1)))))])
        first = self.antigravity_db("first", [gen(b"r1")], [(15, message((1, message((1, 1_771_000_300))), (20, b"")))])
        self.assertEqual(read("Antigravity", first)[0][2], 1_771_000_300)
        expected = ("google", "gemini-4-neon", [500, 340, 16000, 0], None)
        self.assertEqual(rows("Antigravity", path), [expected, expected])
        self.assertEqual([r[2] for r in read("Antigravity", path)], [1_771_000_100, 1_771_000_200])
        line = {"type": "PLANNER_RESPONSE", "step_index": 1, "model": "gemini-3-flash-a", "input_tokens": 9,
                "output_tokens": 8, "thinking_output_tokens": 3, "created_at": "2026-05-01T10:00:00Z"}
        log = "antigravity-cli/brain/{}/.system_generated/logs/transcript.jsonl"
        covered = self.lines(log.format("c"), [line])
        self.assertEqual(rows("Antigravity", covered), [])
        self.assertEqual(BESIDE["Antigravity"](str(covered)), [path])
        self.assertEqual(rows("Antigravity", self.lines(log.format("d"), [line])),
                         [("google", "gemini-3.5-flash", [9, 8, 0, 0], None)])


if __name__ == "__main__":
    unittest.main()
