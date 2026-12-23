import glob
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from readers import crush, forge, goose, hermes, mux, opencode, opendesign, zcode, zed


def reader(module, name):
    return next(r for r in module.READERS if r.name == name)


class Family(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def db(self, name, tables):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        for table, records in tables.items():
            columns = list(dict.fromkeys(k for r in records for k in r))
            db.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
            for r in records:
                db.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns))})",
                           [json.dumps(v) if isinstance(v, (dict, list)) else v for v in map(r.get, columns)])
        db.commit()
        db.close()
        return str(path)

    def jsonl(self, name, *entries):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return str(path)

    def rows(self, sessions):
        return [r for s in sessions for r in s["rows"]]

    def tokens(self, sessions):
        return [r[6] for r in self.rows(sessions)]

    def message(self, **more):
        return {"role": "assistant", "modelID": "claude-sonnet-4", "providerID": "anthropic", "cost": 0.05,
                "time": {"created": 1700000000000}, **more,
                "tokens": {"input": 1000, "output": 500, "reasoning": 100, "cache": {"read": 200, "write": 50},
                           **more.get("tokens", {})}}

    def test_opencode_json_and_database_copies_share_a_key(self):
        data = self.message()
        path = self.jsonl("storage/message/ses_1/msg_1.json", {**data, "id": "msg_1", "sessionID": "ses_1"})
        database = self.db("opencode.db", {
            "message": [{"id": "msg_1", "session_id": "ses_1", "data": data},
                        {"id": "fork", "session_id": "ses_2", "data": data}],
            "session": [{"id": "ses_1", "directory": "/tmp/repo", "title": "T"}]})
        parse = reader(opencode, "OpenCode").parse
        rows = self.rows(parse(path)) + self.rows(parse(database))
        self.assertEqual(rows[0][6], [1000, 500, 200, 50])
        self.assertEqual(rows[0][7], [0, 0.05, 0, 0])
        self.assertEqual(len({r[0] for r in rows}), 1)
        self.assertEqual(parse(database)[0]["cwd"], "/tmp/repo")

    def test_database_versions(self):
        total = self.message(tokens={"total": 1850})
        v2 = {"model": {"id": "claude-sonnet-4", "providerID": "anthropic"}, "time": {"created": 1783882279705},
              "tokens": {"input": 5519, "output": 20, "reasoning": 23, "cache": {"read": 100, "write": 50}}}
        compact = {**v2, "tokens": {"input": 7, "output": 1}}
        untimed = {k: v for k, v in compact.items() if k != "time"}
        path = self.db("opencode.db", {
            "message": [{"id": "a", "session_id": "s", "data": total},
                        {"id": "b", "session_id": "s", "data": self.message()},  # Migrated: "b" below replaces it.
                        {"id": "sdk", "session_id": "s", "data": self.message(providerID="claude-agent")}],
            "session_message": [
                {"id": "b", "session_id": "s", "type": "assistant", "data": v2, "time_created": 1},
                {"id": "c", "session_id": "s", "type": "compaction", "data": {**compact, "status": "failed"},
                 "time_created": 1},
                {"id": "d", "session_id": "s", "type": "compaction", "data": {**untimed, "status": "completed"},
                 "time_created": 1783882280000}]})
        got = reader(opencode, "OpenCode").parse(path)
        self.assertEqual(self.tokens(got), [[5519, 43, 100, 50], [7, 1, 0, 0], [1000, 600, 200, 50]])
        self.assertEqual(self.rows(got)[1][2], 1783882280)

    def test_kilo_and_mimo_take_step_cost_not_message_cost(self):
        tables = {"message": [{"id": "m", "session_id": "s", "data": self.message(cost=9)}],
                  "part": [{"message_id": "m", "data": {"type": "step-finish", "cost": 0.25}}]}
        kilo = self.rows(reader(opencode, "Kilo CLI").parse(self.db("kilo.db", tables)))[0]
        mimo = self.rows(reader(opencode, "MiMoCode").parse(self.db("mimocode.db", tables)))[0]
        self.assertEqual((kilo[6], kilo[7]), ([1000, 500, 200, 50], [0, 0.25, 0, 0]))
        self.assertEqual(mimo[6], [1000, 600, 200, 50])

    def test_icodemate_cli_reads_claude_layout(self):
        path = self.jsonl("p/s.jsonl", {"type": "assistant", "requestId": "r", "timestamp": "2026-01-01T00:00:00Z",
                                        "message": {"id": "m", "model": "glm-4.6",
                                                    "usage": {"input_tokens": 3, "output_tokens": 4}}})
        only = self.rows(reader(opencode, "IcodeMate").parse(path))[0]
        self.assertEqual((only[3], only[6]), ("unknown", [3, 4, 0, 0]))

    def test_crush_counts_cost_of_root_sessions_only(self):
        s = {"title": "t", "prompt_tokens": 100, "completion_tokens": 9, "updated_at": 1700000000}
        path = self.db("p/.crush/crush.db", {
            "sessions": [{**s, "id": "a", "parent_session_id": None, "cost": 0.5},
                         {**s, "id": "b", "parent_session_id": "a", "cost": 0.2}],
            "messages": [{"session_id": "a", "model": m, "provider": p} for m, p in
                         (("glm-5", "zai"), ("gpt-5", "openai"), ("gpt-5", "openai"), ("", None), ("", None), ("", None))]})
        got = crush.parse(path)
        self.assertEqual([(r[3], r[4], r[6], r[7]) for r in self.rows(got)],
                         [("openai", "gpt-5", [0, 0, 0, 0], [0, 0.5, 0, 0])])
        self.assertEqual(got[0]["cwd"], str(self.dir / "p"))
        (self.dir / "projects.json").write_text(json.dumps({"projects": [{"path": str(self.dir / "p"), "data_dir": ".crush"}]}))
        with mock.patch.object(crush, "setting", return_value=str(self.dir)):
            self.assertEqual(crush.files(), [path])
            for text in ('{"projects": null}', '{"projects": [{"pa'):  # No project yet, and a half-written file.
                (self.dir / "projects.json").write_text(text)
                self.assertEqual(crush.files(), [])

    def test_crush_database_from_before_providers(self):
        path = self.db("crush.db", {
            "sessions": [{"id": "a", "title": "t", "parent_session_id": None, "cost": 0.5, "updated_at": 1700000000}],
            "messages": [{"session_id": "a", "model": "gpt-5"}]})
        self.assertEqual(self.rows(crush.parse(path))[0][4], "gpt-5")

    def goose_session(self, **more):
        return {"id": "s", "name": "n", "working_dir": "/w", "provider_name": "anthropic", "created_at": "2026-01-01 10:00:00",
                "model_config_json": {"model_name": "claude-sonnet-4"}, **more}

    def test_goose_session_totals(self):
        path = self.db("sessions.db", {"sessions": [self.goose_session(
            accumulated_input_tokens=100, accumulated_output_tokens=20, accumulated_total_tokens=130,
            accumulated_cache_read_tokens=40, accumulated_cache_write_tokens=5,
            input_tokens=10, output_tokens=2, total_tokens=12)]})
        only = self.rows(goose.parse(path))[0]
        self.assertEqual((only[2], only[6]), (1767261600, [55, 30, 40, 5]))

    def test_goose_zero_is_a_value_and_empty_is_not(self):
        path = self.db("sessions.db", {"sessions": [
            self.goose_session(accumulated_input_tokens=100, accumulated_output_tokens=0, output_tokens=2,
                               accumulated_cost=0.0),
            self.goose_session(id="old", accumulated_input_tokens=None, input_tokens=10, output_tokens=2)]})
        self.assertEqual([(r[6], r[7]) for r in self.rows(goose.parse(path))],
                         [([100, 0, 0, 0], [0, 0.0, 0, 0]), ([10, 2, 0, 0], None)])

    def test_goose_leaves_other_tools_requests_to_their_own_logs(self):
        path = self.db("sessions.db", {"sessions": [
            self.goose_session(id=name, provider_name=name, accumulated_input_tokens=100)
            for name in ("claude-code", "claude-acp", "codex", "codex-acp", "gemini-cli", "copilot-acp", "pi-acp",
                         "chatgpt_codex", "gemini_oauth", "cursor-agent", "amp-acp")]})
        self.assertEqual([r[3] for r in self.rows(goose.parse(path))],
                         ["chatgpt-codex", "gemini-oauth", "cursor-agent", "amp-acp"])

    def test_goose_ledger_is_not_counted_twice(self):
        entry = {"session_id": "s", "model": "claude-sonnet-4", "cost_source": "x", "created_timestamp": 1767261700,
                 "cache_read_tokens": 0, "cache_write_tokens": 0, "cost": None}
        for carried, rest in ((0.1, 0.2), (None, None)):  # An entry without a cost may be part of the rest.
            path = self.db(f"{carried}/sessions.db", {
                "sessions": [self.goose_session(accumulated_input_tokens=160, accumulated_output_tokens=31,
                                                accumulated_total_tokens=191, accumulated_cost=0.5)],
                "usage_ledger": [
                    {**entry, "id": 1, "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                     "cache_read_tokens": 40, "cost": 0.2},
                    {**entry, "id": 2, "input_tokens": 50, "output_tokens": 10, "total_tokens": 60, "model": None,
                     "cost_source": "carried_forward", "cost": carried}]})
            got = self.rows(goose.parse(path))
            self.assertEqual([(r[2], r[6]) for r in got], [
                (1767261700, [60, 20, 40, 0]), (1767261600, [50, 10, 0, 0]), (1767261600, [10, 1, 0, 0])])
            self.assertEqual([r[7] and round(r[7][1], 6) for r in got], [0.2, carried, rest])

    def test_hermes_adds_only_what_model_rows_miss(self):
        s = {"model": "claude-sonnet-4", "billing_provider": "anthropic", "started_at": 1700000000.5, "title": "t",
             "input_tokens": 100, "output_tokens": 50, "cache_read_tokens": 30, "cache_write_tokens": 20,
             "estimated_cost_usd": 1.0, "actual_cost_usd": None}
        entry = {**s, "session_id": "new", "task": "", "input_tokens": 60, "output_tokens": 50,
                 "cache_read_tokens": 0, "cache_write_tokens": 0, "estimated_cost_usd": 0.25, "first_seen": 1700000100.0}
        path = self.db("state.db", {
            "sessions": [{**s, "id": "new"}, {**s, "id": "old"}, {**s, "id": "priced"}],
            "session_model_usage": [
                entry,
                {**entry, "billing_base_url": "other", "input_tokens": 10, "output_tokens": 0, "estimated_cost_usd": 0},
                {**entry, "task": "compression", "model": "gpt-5", "billing_provider": "openai",
                 "input_tokens": 9, "output_tokens": 1, "estimated_cost_usd": 0.1},
                {**entry, "session_id": "priced"}]})
        rows = self.rows(hermes.parse(path))
        self.assertEqual([(r[0][0], r[2], r[4], r[6], r[7] and r[7][1]) for r in rows], [
            ("new", 1700000100, "claude-sonnet-4", [60, 50, 0, 0], 0.25),
            ("new", 1700000100, "claude-sonnet-4", [10, 0, 0, 0], None),
            ("new", 1700000100, "gpt-5", [9, 1, 0, 0], 0.1),
            ("new", 1700000000.5, "claude-sonnet-4", [30, 0, 30, 20], None),  # Its cost may include the unpriced row.
            ("old", 1700000000.5, "claude-sonnet-4", [100, 50, 30, 20], 1.0),
            ("priced", 1700000100, "claude-sonnet-4", [60, 50, 0, 0], 0.25),
            ("priced", 1700000000.5, "claude-sonnet-4", [40, 0, 30, 20], 0.75)])
        self.assertEqual(len({r[0] for r in rows}), 7)

    def test_hermes_fork_without_provider_columns(self):
        s = {"model": "ossington-5", "started_at": 1789094215.0, "input_tokens": 5200, "output_tokens": 310,
             "cache_read_tokens": 4100, "cache_write_tokens": 250, "estimated_cost_usd": None, "actual_cost_usd": 0.0}
        path = self.db("state.db", {
            "sessions": [{**s, "id": "a"}],
            "session_model_usage": [{**s, "session_id": "a", "cache_read_tokens": 0, "cache_write_tokens": 0}]})
        rows = self.rows(hermes.parse(path))
        self.assertEqual([(r[3], r[6], r[7]) for r in rows],
                         [("unknown", [5200, 310, 0, 0], None), ("unknown", [0, 0, 4100, 250], None)])

    def test_zed_adds_only_what_the_request_map_misses(self):
        thread = {"model": {"provider": "zed.dev", "model": "claude-sonnet-4"},
                  "request_token_usage": {"u1": {"input_tokens": 100, "output_tokens": 10, "cache_read_input_tokens": 5}},
                  "cumulative_token_usage": {"input_tokens": 300, "output_tokens": 30, "cache_read_input_tokens": 5,
                                             "cache_creation_input_tokens": 7}}
        base = {"summary": "s", "updated_at": "2026-01-01T00:00:00+00:00", "data_type": "json", "data": thread}
        path = self.db("threads.db", {"threads": [{**base, "id": "t"}, {**base, "id": "i", "data": {**thread, "imported": True}}]})
        got = zed.parse(path)
        self.assertEqual(self.tokens(got), [[100, 10, 5, 0], [200, 20, 0, 7]])
        self.assertEqual(self.rows(got)[0][3], "zed")
        path = self.db("new.db", {"threads": [{**base, "id": "t", "data": {**thread, "model": None},
                                               "folder_paths": "/a\n/b", "folder_paths_order": "1,0"}]})
        got = zed.parse(path)
        self.assertEqual((got[0]["cwd"], self.rows(got)[0][4], len(self.rows(got))), ("/b", "unknown", 2))

    def test_zcode_splits_cache_out_of_input(self):
        r = {"session_id": "s", "model_id": "GLM-4.6", "provider_id": "builtin:zai-coding-plan",
             "started_at": 1700000000000, "completed_at": None, "input_tokens": 1000, "output_tokens": 200,
             "reasoning_tokens": 50, "cache_read_input_tokens": 600, "cache_creation_input_tokens": 100,
             "status": "completed"}
        path = self.db("db.sqlite", {"model_usage": [
            {**r, "id": "inclusive", "computed_total_tokens": 1200},
            {**r, "id": "apart", "computed_total_tokens": 1950},
            {**r, "id": "failed", "computed_total_tokens": 1200, "status": "error"}]})
        got = zcode.parse(path)
        self.assertEqual(self.tokens(got), [[300, 200, 600, 100], [1000, 250, 600, 100]])
        self.assertEqual(self.rows(got)[0][3:5], ("zai", "glm-4.6"))

    def test_open_design_events(self):
        usage = {"type": "usage", "usage": {"input_tokens": 1000, "output_tokens": 200, "cached_read_tokens": 50,
                                            "thought_tokens": 25}}
        path = self.jsonl("runs/run-1/events.jsonl",
                          {"id": "a", "event": "start", "data": {"model": "openai-codex:gpt-5.5"}},
                          {"id": "u", "event": "agent", "timestamp": 1782122405000, "data": usage},
                          {"id": "u", "event": "agent", "timestamp": 1782122406000, "data": usage},
                          {"id": "untimed", "event": "agent", "data": usage})
        rows = self.rows(opendesign.parse(path))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][3:5] + (rows[0][6],), ("openai-codex", "gpt-5.5", [950, 225, 50, 0]))
        self.assertEqual(rows[0][0], rows[1][0])

    def test_forge_takes_cached_tokens_out_of_prompt(self):
        messages = [
            {"message": {"text": {"role": "System", "content": "<current_working_directory>/w</current_working_directory>"}}},
            {"message": {"text": {"role": "User", "content": "fix it"}}},
            {"message": {"text": {"role": "Assistant", "model": "m", "timestamp": "2026-01-01T10:00:05.000000001Z"}},
             "usage": {"prompt_tokens": {"actual": 100}, "completion_tokens": {"actual": 9},
                       "cached_tokens": {"actual": 60}}}]
        path = self.db(".forge.db", {"conversations": [{
            "conversation_id": "c", "title": "t", "context": {"messages": messages},
            "created_at": "2026-01-01 10:00:00", "updated_at": None}]})
        got = forge.parse(path)
        self.assertEqual(self.tokens(got), [[40, 9, 60, 0]])
        self.assertEqual((got[0]["cwd"], got[0]["prompt"], self.rows(got)[0][2]), ("/w", "fix it", 1767261605))

    def test_mux_chat_and_subagent(self):
        line = {"id": "m1", "role": "assistant", "metadata": {
            "model": "anthropic:claude-opus-4-6", "timestamp": 1700000000000,
            "usage": {"inputTokens": 1000, "outputTokens": 100, "cachedInputTokens": 600, "reasoningTokens": 30},
            "providerMetadata": {"anthropic": {"cacheCreationInputTokens": 100}}}}
        (self.dir / "config.json").write_text(json.dumps({"projects": [["/w", {"workspaces": [{"id": "ws"}]}]]}))
        self.jsonl("sessions/ws/chat.jsonl", line)
        self.jsonl("sessions/ws/subagent-transcripts/child/chat.jsonl", {**line, "id": "m2"})
        self.jsonl("sessions/fork/chat.jsonl", line)
        # Some Gemini records show more reasoning than output.
        gemini = {"id": "g", "role": "assistant", "metadata": {
            "model": "google:gemini-3", "timestamp": 1700000000000,
            "usage": {"inputTokens": 10, "outputTokens": 5, "reasoningTokens": 30}}}
        self.assertEqual(self.tokens(mux.parse(self.jsonl("other/ws/chat.jsonl", gemini, {**gemini, "metadata": {
            **gemini["metadata"], "timestamp": None}}))), [[10, 30, 0, 0]])
        with mock.patch.object(mux, "folder", return_value=self.dir):
            paths = [p for pattern in mux.files() for p in glob.glob(pattern)]
        self.assertEqual({p for path in paths for p in mux.READERS[0].beside(path)}, {self.dir / "config.json"})
        got = [s for p in paths for s in mux.parse(p)]
        self.assertEqual(self.tokens(got), [[300, 100, 600, 100]] * 3)
        self.assertEqual(sorted((s["id"], s["cwd"] or "") for s in got), [("fork", ""), ("ws", "/w"), ("ws", "/w")])
        self.assertEqual(self.rows(got)[0][3:5], ("anthropic", "claude-opus-4-6"))
        self.assertEqual(len({r[0] for r in self.rows(got)}), 2)


if __name__ == "__main__":
    unittest.main()
