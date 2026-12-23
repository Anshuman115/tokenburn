"""Readers for GitHub Copilot, Gemini CLI, Qwen Code, Kimi and Mistral Vibe, on synthetic logs shaped like upstream's."""
import glob
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from common import epoch
from readers import copilot, gemini, kimi, qwen, vibe


def unique(*sessions):
    """What collect.py counts: one row for each key."""
    return {r[0]: r for s in sessions for r in s["rows"]}


def tokens(rows):
    return [r[6] for r in rows.values()]


def total(rows):
    return [sum(column) for column in zip(*tokens(rows))]


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for patch in (mock.patch("common.config", return_value={}), mock.patch.dict(os.environ)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("KIMI_MODEL_NAME", None)

    def write(self, name, *records, whole=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(whole) if whole is not None else "".join(json.dumps(r) + "\n" for r in records))
        return str(path)

    def database(self, name, table, rows):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        for made, columns in table.items():
            db.execute(f"create table {made} ({columns})")
        for made, values in rows:
            db.execute(f"insert into {made} ({','.join(values)}) values ({','.join('?' * len(values))})",
                       list(values.values()))
        db.commit()
        db.close()
        return str(path)


def usage(inp, out, read, write):
    return {"inputTokens": inp, "outputTokens": out, "cacheReadTokens": read, "cacheWriteTokens": write}


def start(at="2026-01-01T09:00:00.000Z"):
    return {"type": "session.start", "id": f"start {at}", "timestamp": at, "data": {"context": {"cwd": "/work/app"}}}


def record(inp, out, read, write, at="2026-01-01T10:00:00.000Z", event="e1", source=None):
    accounting = {"accounting": {"sourceSessionId": source}} if source else {}
    return {"type": "session.usage_record", "id": event, "timestamp": at,
            "data": {"usage": {"model": "claude-sonnet-4.5-1m", "apiCallId": "call-1", **accounting,
                               "copilotUsage": {"totalNanoAiu": 2_000_000_000}, **usage(inp, out, read, write)}}}


def shutdown(event, at, *counts, model="claude-sonnet-4.5-1m", nano=0, current=None):
    return {"type": "session.shutdown", "id": event, "timestamp": at, "data": {
        "currentModel": current, "modelMetrics": {model: {"usage": usage(*counts), "totalNanoAiu": nano}}}}


class CopilotCli(Base):
    TABLES = {"sessions": "id text, cwd text",
              "assistant_usage_events": "id integer primary key, session_id text, model text, input_tokens integer,"
                                        " output_tokens integer, cache_read_tokens integer, cache_write_tokens integer,"
                                        " total_nano_aiu integer, created_at text"}

    def call(self, inp, out, read, write, at):
        return "assistant_usage_events", {
            "session_id": "s1", "model": "claude-sonnet-4.5-1m", "input_tokens": inp, "output_tokens": out,
            "cache_read_tokens": read, "cache_write_tokens": write, "created_at": at}

    def store(self, *calls):
        return self.database("session-store.db", self.TABLES,
                             [("sessions", {"id": "s1", "cwd": "/work/app"}), *calls])

    def test_a_request_in_the_log_the_store_and_the_exit_totals_counts_once(self):
        # Two equal calls in the store are two requests.
        store = self.store(self.call(1000, 100, 600, 50, "2026-01-01 10:00:00"),
                           self.call(500, 50, 200, 0, "2026-01-01 10:30:00"),
                           self.call(500, 50, 200, 0, "2026-01-01 10:40:00"))
        log = self.write("session-state/s1/events.jsonl",
                         start(), {"type": "user.message", "data": {"content": "Fix the build"}},
                         record(1000, 100, 600, 50),
                         shutdown("x1", "2026-01-01T11:00:00.000Z", 3000, 300, 1600, 50))
        sessions = copilot.parse(log) + copilot.parse(store)
        rows = unique(*sessions)
        self.assertEqual(len(rows), 4)
        # Together they are exactly the CLI's own total, with cache taken out of input.
        self.assertEqual(total(rows), [1350, 300, 1600, 50])
        self.assertCountEqual(tokens(rows), [[350, 100, 600, 50], [300, 50, 200, 0], [300, 50, 200, 0],
                                             [400, 100, 600, 0]])
        first = sessions[0]["rows"][0]
        self.assertEqual(first[4], "claude-sonnet-4-5")
        self.assertEqual(first[7], [0, 0.02, 0, 0])
        self.assertEqual((sessions[0]["id"], sessions[0]["cwd"], sessions[0]["prompt"]), ("s1", "/work/app", "Fix the build"))
        self.assertEqual(min(r[2] for r in sessions[1]["rows"]), epoch("2026-01-01T10:00:00+00:00"))

    def test_exit_totals_are_running_totals_that_compaction_restarts(self):
        log = self.write("session-state/s1/events.jsonl",
                         shutdown("x1", "2026-01-01T11:00:00Z", 3000, 300, 1600, 50),
                         shutdown("x2", "2026-01-01T12:00:00Z", 3500, 350, 1800, 50),
                         shutdown("x3", "2026-01-01T13:00:00Z", 100, 10, 0, 0))
        self.assertEqual(tokens(unique(*copilot.parse(log))),
                         [[1350, 300, 1600, 50], [300, 50, 200, 0], [100, 10, 0, 0]])

    def test_an_event_written_twice_counts_once(self):
        first = record(10, 5, 0, 0)
        log = self.write("session-state/s1/events.jsonl", start(), first, first, record(10, 5, 0, 0, event="e2"))
        self.assertEqual(total(unique(*copilot.parse(log))), [20, 10, 0, 0])

    def test_the_start_of_a_long_log_is_in_an_archive(self):
        moved = [start(), record(10, 5, 0, 0), shutdown("x1", "2026-01-01T11:00:00Z", 100, 50, 0, 0)]
        archive = self.write("session-state/s1/events.1.jsonl", *moved)
        # The new log repeats some of what it moved.
        log = self.write("session-state/s1/events.jsonl", *moved[1:], shutdown("x2", "2026-01-01T12:00:00Z", 130, 60, 0, 0))
        self.assertEqual(tokens(unique(*copilot.parse(log))), [[10, 5, 0, 0], [90, 45, 0, 0], [30, 10, 0, 0]])
        self.assertIn(Path(archive), copilot.beside(log))

    def test_auto_and_the_model_it_picked_are_two_counters(self):
        log = self.write("session-state/s1/events.jsonl", start(),
                         shutdown("x1", "2026-01-01T11:00:00Z", 200, 20, 0, 0, model="auto", current="gpt-5.4"),
                         shutdown("x2", "2026-01-01T12:00:00Z", 100, 10, 0, 0, model="gpt-5.4", current="gpt-5.4"))
        self.assertEqual([(r[4], r[6]) for r in copilot.parse(log)[0]["rows"]],
                         [("gpt-5.4", [200, 20, 0, 0]), ("gpt-5.4", [100, 10, 0, 0])])

    def test_exit_totals_carry_the_billed_credits(self):
        log = self.write("session-state/s1/events.jsonl", start(), record(100, 10, 0, 0),
                         shutdown("x1", "2026-01-01T11:00:00Z", 300, 30, 0, 0, nano=5_000_000_000))
        self.assertEqual([r[7] for r in copilot.parse(log)[0]["rows"]], [[0, 0.02, 0, 0], [0, 0.03, 0, 0]])

    def test_a_fork_counts_only_what_came_after_it(self):
        parents = [record(100, 10, 0, 0, at="2026-01-01T10:00:00Z", source="s1"),
                   shutdown("x1", "2026-01-01T11:00:00Z", 500, 50, 0, 0)]
        parent = self.write("session-state/s1/events.jsonl", start(), *parents)
        fork = self.write("session-state/s2/events.jsonl", start("2026-01-02T09:00:00Z"), *parents,
                          shutdown("x2", "2026-01-02T10:00:00Z", 600, 60, 0, 0))
        self.assertEqual(tokens(unique(*copilot.parse(fork))), [[100, 10, 0, 0], [100, 10, 0, 0]])
        self.assertEqual(total(unique(*copilot.parse(parent), *copilot.parse(fork))), [600, 60, 0, 0])

    def test_desktop_counts_only_what_the_other_stores_miss(self):
        self.store(self.call(1000, 100, 600, 50, "2026-01-01 10:00:00"),
                   self.call(200, 20, 100, 0, "2026-01-01 10:05:00"))
        self.write("session-state/s1/events.jsonl", record(1000, 100, 600, 50))
        data = self.database("data.db", {"sessions": "id text, title text, model text, total_input_tokens integer,"
                                                     " total_output_tokens integer, total_cached_tokens integer,"
                                                     " total_nano_aiu integer, created_at text"},
                             [("sessions", {"id": "s1", "title": "Build", "model": "gpt-5.2", "total_input_tokens": 1700,
                                            "total_output_tokens": 150, "total_cached_tokens": 900,
                                            "total_nano_aiu": 6_000_000_000, "created_at": "2026-01-01T09:00:00Z"})])
        parsed = copilot.parse(data)
        # 1700 - (1000 + 200) input, of which 900 - 700 cached; 150 - 120 output; 6 - 2 credits.
        [only] = parsed[0]["rows"]
        self.assertEqual((only[6], only[7]), ([300, 30, 200, 0], [0, 0.04, 0, 0]))
        self.assertIn(self.root / "session-state/s1/events.jsonl", copilot.beside(data))
        self.assertEqual(parsed[0]["title"], "Build")


class CopilotEditors(Base):
    def setUp(self):
        super().setUp()
        os.environ["COPILOT_HOME"] = str(self.root / "copilot")

    def test_a_chat_the_cli_ran_is_left_to_the_cli(self):
        chat = self.write("emptyWindowChatSessions/s9.json", whole={"sessionId": "s9", "requests": [
            {"requestId": "r1", "modelId": "copilot/gpt-5.2", "timestamp": 1_770_000_000_000, "promptTokens": 100,
             "completionTokens": 5}]})
        self.assertEqual(tokens(unique(*copilot.parse(chat))), [[100, 5, 0, 0]])
        # A log without usage has nothing to replace the chat with.
        log = self.write("copilot/session-state/s9/events.jsonl", start())
        self.assertIn(Path(log), copilot.beside(chat))
        self.assertEqual(len(copilot.parse(chat)), 1)
        self.write("copilot/session-state/s9/events.jsonl", start(), record(100, 5, 0, 0))
        self.assertEqual(copilot.parse(chat), [])

    def test_vscode_journal_survives_a_cut_line_and_keeps_a_free_request_free(self):
        path = self.write("workspaceStorage/h/chatSessions/c2.jsonl",
                          {"kind": 0, "v": {"creationDate": 1_770_000_000_000, "requests": [
                              {"requestId": "r1", "modelId": "copilot/gpt-5.2", "completionTokens": 5, "copilotCredits": 0}]}},
                          {"kind": 1, "k": ["requests", 1, "result"], "v": {"metadata": {"promptTokens": 9}}})
        with open(path, "a") as fh:
            fh.write('{"kind": 1, "k": ["requ')
        self.assertEqual([(r[6], r[7]) for r in copilot.parse(path)[0]["rows"]], [([0, 5, 0, 0], [0, 0, 0, 0])])

    def test_vscode_journal_keeps_removed_requests_and_skips_other_models(self):
        path = self.write(
            "workspaceStorage/h/chatSessions/c1.jsonl",
            {"kind": 0, "v": {"sessionId": "c1", "creationDate": 1_770_000_000_000, "requests": []}},
            {"kind": 2, "k": ["requests"], "v": [{"requestId": "r1", "modelId": "copilot/gpt-5.2",
                                                  "message": {"text": "Explain this"}}]},
            {"kind": 1, "k": ["requests", 0, "result"], "v": {"metadata": {"promptTokens": 1000, "outputTokens": 50}}},
            {"kind": 2, "k": ["requests"], "i": 0, "v": [{"requestId": "r2", "modelId": "copilot/claude-sonnet-4.5"}]},
            {"kind": 1, "k": ["requests", 0, "modelTotals"],
             "v": [{"inputTokens": 1000, "cachedTokens": 800, "outputTokens": 40}]},
            {"kind": 1, "k": ["requests", 0, "copilotCredits"], "v": 3},
            {"kind": 2, "k": ["requests"], "v": [{"requestId": "r3", "modelId": "ollama/llama",
                                                  "promptTokens": 9, "completionTokens": 9}]})
        self.write("workspaceStorage/h/workspace.json", whole={"folder": "file:///work/my%20app"})
        [chat] = copilot.parse(path)
        rows = unique(chat)
        self.assertCountEqual([(r[4], r[6], r[7]) for r in rows.values()], [
            ("gpt-5.2", [1000, 50, 0, 0], None), ("claude-sonnet-4-5", [200, 40, 800, 0], [0, 0.03, 0, 0])])
        self.assertEqual((chat["id"], chat["cwd"], chat["prompt"]), ("c1", "/work/my app", "Explain this"))

    def test_visual_studio_counts_chat_spans_once_and_not_agent_spans(self):
        def span(span_id, operation, inp, out):
            attributes = {"gen_ai.operation.name": operation, "gen_ai.conversation.id": "v1",
                          "gen_ai.response.model": "gpt-5.4", "gen_ai.usage.input_tokens": inp,
                          "gen_ai.usage.output_tokens": out}
            return {"traceId": "t", "spanId": span_id, "name": f"{operation} gpt-5.4",
                    "startTimeUnixNano": "1781293600000000000",
                    "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attributes.items()]}

        def trace(name, *spans):
            return self.write(name, {"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]})

        chat = span("a", "chat", "11294", "241")
        first = trace("1_VSGitHubCopilot_traces.jsonl", chat, span("b", "invoke_agent", "11294", "241"))
        second = trace("2_VSGitHubCopilot_traces.jsonl", chat)
        rows = unique(*copilot.parse(first), *copilot.parse(second))
        self.assertEqual(tokens(rows), [[11294, 241, 0, 0]])
        self.assertEqual(next(iter(rows.values()))[2], 1781293600)


class Gemini(Base):
    def test_home_variable_is_the_folder_that_holds_dot_gemini(self):
        os.environ["GEMINI_CLI_HOME"] = str(self.root)
        chat = self.write(".gemini/tmp/app/chats/session-1.jsonl", {})
        self.assertIn(chat, glob.glob(gemini.files()[0], recursive=True))

    def test_cached_tokens_are_inside_input(self):
        reply = {"id": "a1", "type": "gemini", "timestamp": "2026-01-01T10:00:00Z", "model": "gemini-3-pro",
                 "tokens": {"input": 1000, "output": 50, "cached": 400, "thoughts": 20, "tool": 10, "total": 1080}}
        partial = {**reply, "tokens": {**reply["tokens"], "output": 5, "total": 1035}}
        project = hashlib.sha256(b"/work/app").hexdigest()
        path = self.write(f"tmp/{project}/chats/session-1.jsonl", {"sessionId": "g1", "projectHash": project},
                          {"id": "u1", "type": "user", "content": [{"text": "Why is it slow"}]},
                          partial, reply, {"$set": {"summary": "Slow query"}})
        projects = self.write("projects.json", whole={"projects": {"/work/app": "app"}})
        self.assertEqual(gemini.READERS[0].beside(path), [Path(projects)])
        [chat] = gemini.parse(path)
        self.assertEqual([r[6] for r in chat["rows"]], [[610, 70, 400, 0]])
        self.assertEqual((chat["id"], chat["cwd"], chat["title"], chat["prompt"]),
                         ("g1", "/work/app", "Slow query", "Why is it slow"))

    def test_older_whole_json_file_with_more_cache_than_input(self):
        path = self.write("tmp/app/chats/session-2.json", whole={"sessionId": "g2", "messages": [
            {"id": "a1", "type": "gemini", "timestamp": "2026-01-01T10:00:00Z", "model": "gemini-2.5-flash",
             "tokens": {"input": 100, "output": 10, "cached": 300, "total": 410}}]})
        self.assertEqual([r[6] for r in gemini.parse(path)[0]["rows"]], [[100, 10, 300, 0]])


class Qwen(Base):
    def test_thoughts_inside_or_beside_the_output_count(self):
        def reply(uuid, candidates, thoughts, total):
            return {"type": "assistant", "uuid": uuid, "sessionId": "q1", "cwd": "/work/app",
                    "timestamp": "2026-01-01T10:00:00Z", "model": "qwen3-coder",
                    "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": candidates,
                                      "thoughtsTokenCount": thoughts, "cachedContentTokenCount": 800,
                                      "totalTokenCount": total}}

        path = self.write("chats/q1.jsonl", reply("1", 100, 30, 1100), reply("2", 100, 30, 1130))
        [chat] = qwen.parse(path)
        self.assertEqual([r[6] for r in chat["rows"]], [[200, 100, 800, 0], [200, 130, 800, 0]])
        self.assertEqual((chat["id"], chat["cwd"]), ("q1", "/work/app"))


class Kimi(Base):
    def test_cli_status_updates_of_one_reply_count_once(self):
        def status(at, output):
            return {"timestamp": at, "message": {"type": "StatusUpdate", "payload": {
                "message_id": "m1", "token_usage": {"input_other": 100, "output": output, "input_cache_read": 900,
                                                    "input_cache_creation": 7}}}}

        folder = hashlib.md5(b"/work/app").hexdigest()
        path = self.write(f"sessions/{folder}/k1/wire.jsonl", {"type": "metadata"}, status(1767261600.5, 5),
                          status(1767261601.5, 60))
        self.write("kimi.json", whole={"work_dirs": [{"path": "/work/app"}]})
        (self.root / "config.toml").write_text('default_model = "kimi-code/k"\n[models."kimi-code/k"]\nmodel = "k-real"\n')
        [chat] = kimi.cli_parse(path)
        [only] = chat["rows"]
        self.assertEqual((only[6], only[2], only[4]), ([100, 60, 900, 7], 1767261601.5, "k-real"))
        self.assertEqual((chat["id"], chat["cwd"]), ("k1", "/work/app"))
        fork = self.write(f"sessions/{folder}/k2/wire.jsonl", status(1767261601.5, 60))
        self.assertEqual(len(unique(chat, *kimi.cli_parse(fork))), 1)

    def test_code_counts_turn_records_only_and_copies_once(self):
        def used(scope, at, inp):
            return {"type": "usage.record", "model": "kimi-code/alias", "usageScope": scope, "time": at,
                    "usage": {"inputOther": inp, "output": 20, "inputCacheRead": 300, "inputCacheCreation": 4}}

        log = [{"type": "llm.request", "model": "k3", "modelAlias": "kimi-code/alias"},
               used("turn", 1_767_261_600_000, 10), used("session", 1_767_261_601_000, 999),
               {**used("turn", 1_767_261_602_000, 888), "agentId": "other"}]
        first = self.write("sessions/wd/s1/agents/main/wire.jsonl", *log)
        fork = self.write("sessions/wd/s2/agents/main/wire.jsonl", *log)
        self.write("sessions/wd/s1/state.json", whole={"workDir": "/work/app", "title": "Port it"})
        [chat] = kimi.work_parse(first)
        rows = unique(chat, *kimi.code_parse(fork))
        self.assertEqual(tokens(rows), [[10, 20, 300, 4]])
        self.assertEqual(next(iter(rows.values()))[2:5], (1_767_261_600, "kimi-code", "k3"))
        self.assertEqual((chat["cwd"], chat["title"]), ("/work/app", "Port it"))

    def test_code_placeholder_model_takes_the_requested_one(self):
        path = self.write("sessions/wd/s3/agents/main/wire.jsonl", {"type": "llm.request", "model": "k3"},
                          *({"type": "usage.record", "model": model, "usageScope": "turn", "time": 1_767_261_600_000 + n,
                             "usage": {"inputOther": 1, "output": 2}}
                            for n, model in enumerate(("__runtime_model__", "kimi-code/__kimi_env_model__", None))))
        self.assertEqual([r[4] for r in kimi.code_parse(path)[0]["rows"]], ["k3"] * 3)

    def test_work_follows_a_moved_data_folder_and_reads_older_sessions(self):
        self.write("kimi-desktop/daimon-storage.json", whole={"shareDir": "/moved"})
        with mock.patch("readers.kimi.app_support", lambda name: self.root / name):
            found = kimi.work_files()
        self.assertIn("/moved/daimon/runtime/kimi-code/home/sessions/*/*/agents/*/wire.jsonl", found)
        old = self.write("home/sessions/wd/conv-1/wire.jsonl", {"timestamp": 1704067202.0, "message": {
            "type": "StatusUpdate", "payload": {"token_usage": {"output": 42}}}})
        self.assertEqual([r[6] for r in kimi.work_parse(old)[0]["rows"]], [[0, 42, 0, 0]])


class Vibe(Base):
    def test_totals_in_meta(self):
        path = self.write("session_1/meta.json", whole={
            "session_id": "v1", "start_time": "2026-01-01T10:00:00+00:00", "title": "Refactor",
            "environment": {"working_directory": "/work/app"}, "config": {"active_model": "devstral"},
            "stats": {"session_prompt_tokens": 5000, "session_completion_tokens": 200, "session_cached_tokens": 4000,
                      "session_cost": 0.5}})
        [chat] = vibe.parse(path)
        [only] = chat["rows"]
        self.assertEqual((only[6], only[7], only[4]), ([1000, 200, 4000, 0], [0, 0.5, 0, 0], "devstral"))
        self.assertEqual((chat["cwd"], chat["title"]), ("/work/app", "Refactor"))

    def snapshot(self, session, counts, **settings):
        """A saved session in the store. Returns the path of its CURRENT."""
        saved = f"unified/{session}/generations/0000000000000001"
        self.write(f"{saved}/projection-state.json", whole={"snapshot": {"session": {
            "createdAt": 1_767_261_600_000, "tokenUsage": dict(zip(("inputTokens", "outputTokens", "cachedInputTokens"), counts))}}})
        self.write(f"{saved}/runtime-state.json", whole={"session_metadata": settings})
        return self.write(f"unified/{session}/CURRENT", whole={"generation": "0000000000000001"})

    def test_unified_session_takes_the_running_total_over_the_calls_left_in_the_journal(self):
        meta = self.write("unified/u1/meta.json", whole={"session_id": "u1", "start_time": "2026-01-01T10:00:00+00:00"})
        current = self.snapshot("u1", (100, 10, 50), active_model="devstral-2")
        journal = self.write(
            "unified/u1/journal/0000000000000001.jsonl",
            {"type": "action_result", "payload": {"result": {"type": "completion_succeeded", "result": {"usage": {
                "input_tokens": 120, "output_tokens": 15, "cached_input_tokens": 60}}}}},
            {"type": "projection_delta", "payload": {"delta": [{"op": "set_envelope", "state": {
                "session": {"tokenUsage": {"inputTokens": 300, "outputTokens": 30, "cachedInputTokens": 200}}}}]}})
        self.assertEqual(vibe.parse(meta), [])
        [only] = vibe.parse(current)[0]["rows"]
        self.assertEqual((only[4], only[6]), ("devstral-2", [100, 30, 200, 0]))
        self.assertIn(Path(journal), vibe.beside(current))

    def test_unified_subagent_has_no_meta_and_runs_its_parents_model(self):
        self.snapshot("parent", (1, 1, 0), active_model="devstral-2")
        child = self.snapshot("child", (100, 10, 0), active_model=None, parent_session_id="parent", cwd="/work/app")
        [chat] = vibe.parse(child)
        self.assertEqual((chat["id"], chat["cwd"]), ("child", "/work/app"))
        self.assertEqual(chat["rows"][0][2:5], (1_767_261_600, "mistral", "devstral-2"))

    def test_unified_session_without_a_snapshot_adds_up_its_calls(self):
        def call(inp, out, cached):
            return {"type": "action_result", "payload": {"result": {"type": "completion_succeeded", "result": {"usage": {
                "input_tokens": inp, "output_tokens": out, "cached_input_tokens": cached, "reasoning_tokens": 100}}}}}

        os.environ["VIBE_HOME"] = str(self.root)
        (self.root / "config.toml").write_text('active_model = "devstral-small-latest"\n')
        meta = self.write("unified/u2/meta.json", whole={"session_id": "u2", "start_time": "2026-01-01T10:00:00+00:00"})
        self.write("unified/u2/journal/0000000000000001.jsonl", call(12000, 1500, 2500), call(8000, 700, 6000))
        [only] = vibe.parse(meta)[0]["rows"]
        self.assertEqual((only[4], only[6]), ("devstral-small-latest", [11500, 2200, 8500, 0]))


if __name__ == "__main__":
    unittest.main()
