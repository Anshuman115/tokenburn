import glob
import json
import os
import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import common
from readers import (
    augure_desktop,
    evener,
    gptme,
    lingtai_tui,
    omnigent,
    opencodereview,
    poolside,
    posit_assistant,
    positron,
    quickdesk,
    shelley,
)


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc).timestamp()


def keys(rows):
    return [r[0] for r in rows]


def tokens(rows):
    return [r[6] for r in rows]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, *lines):
        """One line per record; text is written as it is."""
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines))
        return str(path)

    def database(self, name, script, *inserts):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.executescript(script)
        for sql, *values in inserts:
            db.execute(sql, values)
        db.commit()
        db.close()
        return str(path)

    def found(self, reader, **settings):
        """The files a reader discovers with these settings and no others."""
        with patch.object(common, "config", lambda: {"settings": settings}), patch.dict(os.environ, {}, clear=True):
            return sorted(Path(p).relative_to(self.dir).as_posix()
                          for pattern in reader.files() for p in glob.glob(pattern, recursive=True))


class Gptme(Case):
    def test_usage_model_and_cost(self):
        usage = {"input_tokens": 100, "output_tokens": 20, "cache_read_tokens": 50, "cache_creation_tokens": 4}
        path = self.write(
            "2026-10-20-fix-bug/conversation.jsonl",
            {"role": "user", "content": "hi", "timestamp": "2026-10-20T10:00:00.000000"},
            {"role": "assistant", "content": "a", "timestamp": "2026-10-20T10:00:01.000000", "metadata": {
                "model": "openrouter/z-ai/glm-5.3-flash@z-ai", "cost": 0.000123, "cost_source": "provider",
                "usage": usage}},
            {"role": "assistant", "content": "b", "timestamp": "2026-10-20T10:00:03+00:00",
             "metadata": {"cost": 5, "usage": {"input_tokens": 120, "output_tokens": 8}}})
        [s] = gptme.parse(path)
        first, second = s["rows"]
        self.assertEqual(tokens(s["rows"]), [[100, 20, 50, 4], [120, 8, 0, 0]])
        # A time without a zone is local.
        self.assertEqual(first[2:5], (datetime(2026, 10, 20, 10, 0, 1).timestamp(), "openrouter", "z-ai/glm-5.3-flash"))
        self.assertEqual(second[2:5], (utc(2026, 10, 20, 10, 0, 3), "openrouter", "z-ai/glm-5.3-flash"))  # Carried forward.
        self.assertEqual([first[7], second[7]], [[0, 0.000123, 0, 0], None])  # An estimate is not a charge.
        self.assertEqual(s["prompt"], "hi")


class AugureDesktop(Case):
    def test_old_hermes_schema_counts_each_token_once(self):
        usage = """session_id TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER
            DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0, reasoning_tokens INTEGER DEFAULT 0,
            estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT, cost_source TEXT"""
        self.database(
            "state.db",
            f"""CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, model TEXT, parent_session_id TEXT,
                started_at REAL, ended_at REAL, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER,
                cache_write_tokens INTEGER, reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL,
                cost_status TEXT, cost_source TEXT, title TEXT);
            CREATE TABLE session_model_usage ({usage});
            INSERT INTO sessions VALUES ('s1', 'desktop', 'ossington-5', NULL, 1789094215.0, 1789094500.0,
                5200, 310, 4100, 250, 90, NULL, 0.0, 'estimated', 'augure', 'Augure desktop session');
            INSERT INTO session_model_usage (session_id, model, input_tokens, output_tokens)
                VALUES ('s1', 'ossington-5', 5200, 310);""")
        self.assertEqual(self.found(augure_desktop, AUGURE_DESKTOP_DIR=str(self.dir)), ["state.db"])
        [s] = augure_desktop.READERS[0].parse(str(self.dir / "state.db"))
        self.assertEqual([sum(column) for column in zip(*tokens(s["rows"]))], [5200, 310, 4100, 250])


class Positron(Case):
    def test_replayed_edit_log(self):
        def request(name, model):
            return {"requestId": name, "modelId": model, "timestamp": 1735689600000, "message": {"text": "do it"}}

        def result(prompt, output, **more):
            return {"metadata": {"promptTokens": prompt, "outputTokens": output, **more}}

        chat = self.write(
            "workspaceStorage/h/chatSessions/c.jsonl",
            {"kind": 0, "v": {"sessionId": "c", "creationDate": 1735689000000, "requests": []}},
            {"kind": 2, "k": ["requests"], "v": [request("r1", "copilot/claude-opus-4.8")]},
            {"kind": 2, "k": ["requests"], "v": [request("dropped", "x/y")]},
            {"kind": 2, "k": ["requests"], "v": [request("r2", "anthropic/claude-haiku-4.5")], "i": 1},
            {"kind": 1, "k": ["requests", 0, "result"], "v": result(9, 9)},
            {"kind": 1, "k": ["requests", 0, "result"], "v": result(100, 7)},
            {"kind": 1, "k": ["requests", 1, "result"], "v": result(30, 2, resolvedModel="claude-sonnet-4.5")})
        self.write("workspaceStorage/h/workspace.json", {"folder": "file:///tmp/my%20repo"})
        stale = self.write("workspaceStorage/h/chatSessions/c.json",
                           {"requests": [{**request("old", "a/b"), "result": result(1, 1)}]})
        [s] = positron.parse(chat)
        self.assertEqual(keys(s["rows"]), ["r1", "r2"])
        self.assertEqual(tokens(s["rows"]), [[100, 7, 0, 0], [30, 2, 0, 0]])
        self.assertEqual([r[3:5] for r in s["rows"]],
                         [("github-copilot", "claude-opus-4-8"), ("anthropic", "claude-sonnet-4-5")])
        self.assertEqual(s["cwd"], str(Path("/tmp/my repo")))
        self.assertEqual(positron.parse(stale), [])


class PositAssistant(Case):
    def test_messages_and_sidecar(self):
        def message(i, role, model, usage, stamp=None):
            meta = {"modelId": model, "providerId": "positai", "usage": usage, "timestamp": stamp}
            return {"id": i, "message": {"role": role, "content": "hello",
                                         "providerOptions": {"providerMetadata": {"positai": meta}}}}

        def event(model, n, read, write, stamp):
            return {"type": "usage", "kind": "keepalive", "timestamp": stamp, "providerId": "anthropic",
                    "modelId": model, "inputTokens": n, "outputTokens": 1, "cacheReadTokens": read,
                    "cacheWriteTokens": write}

        usage = {"inputTokens": 10, "outputTokens": 5, "cacheReadTokens": 0, "cacheWriteTokens": 100}
        messages = [message(0, "user", "claude-sonnet-4-5", usage),
                    message(1, "assistant", "claude-sonnet-4-5", usage, 1735689601000),
                    message(2, "assistant", "zai-org/GLM-4.7", {"inputTokens": 0, "outputTokens": 7,
                                                                 "cacheReadTokens": 20, "cacheWriteTokens": 80})]
        tree = {"root": {"timestamp": 1735689600000, "title": "T"},
                "messages": [{"id": "n1", "timestamp": 1735689700000, "lmMessageIds": [0, 1, 2]}]}
        self.write("ws1/workspace.json", {"path": "/work/repo"})
        self.write("ws1/conv/lm-messages.jsonl", *messages)
        self.write("ws1/conv/usage-events.jsonl", event("claude-sonnet-4-5", 3, 24600, 50, 1735689900000),
                   event("glm-4.7", 0, 600, 300, 0))
        [s] = posit_assistant.parse(self.write("ws1/conv/conversation.json", tree))
        self.assertEqual(tokens(s["rows"]),
                         [[10, 5, 0, 100], [80, 7, 20, 0], [3, 1, 24600, 50], [300, 1, 600, 0]])
        self.assertEqual([r[2] for r in s["rows"]], [1735689601, 1735689700, 1735689900, 1735689600])
        self.assertEqual((s["cwd"], s["title"], s["prompt"]), ("/work/repo", "T", "hello"))
        self.assertTrue(all(path.exists() for path in posit_assistant.beside(str(self.dir / "ws1/conv/conversation.json"))))

        fork = self.write("ws1/conv/subagents/sub/conversation.json", tree)
        self.write("ws1/conv/subagents/sub/lm-messages.jsonl", messages[1])
        [copy] = posit_assistant.parse(fork)
        self.assertEqual(copy["rows"][0][0], s["rows"][0][0])  # A copied message counts once.
        self.assertEqual(copy["cwd"], "/work/repo")


class Poolside(Case):
    def test_inferences(self):
        def event(kind, step=None, **body):
            return {"timestamp": "2026-07-08T07:21:00.000000-04:00", "type": kind, "step_id": step,
                    kind.replace(".", "_"): body}

        def end(step, n, read=0):
            return event("tool_call.inference.end", step, input_tokens=n, output_tokens=50,
                         cache_read_input_tokens=read, cache_write_input_tokens=0)

        path = self.write(
            "trajectories/trajectory-agent_1.ndjson",
            event("session.start", working_directories=["/test/project"], prompt=""),
            event("session.input", prompt="fix"),
            event("tool_call.inference.start", "a", chat_completion_request={"model": "poolside/laguna-m.1"}),
            end("a", 1000, 500), end("b", 7), end(None, 999))
        self.assertEqual(self.found(poolside, POOLSIDE_DIR=str(self.dir)), ["trajectories/trajectory-agent_1.ndjson"])
        [s] = poolside.parse(path)
        self.assertEqual(tokens(s["rows"]), [[1000, 50, 500, 0], [7, 50, 0, 0]])
        self.assertEqual([r[4] for r in s["rows"]], ["poolside/laguna-m.1"] * 2)
        self.assertEqual(keys(s["rows"]), [("agent_1", "a"), ("agent_1", "b")])
        self.assertEqual(s["rows"][0][2], utc(2026, 7, 8, 11, 21))
        self.assertEqual((s["cwd"], s["prompt"]), ("/test/project", "fix"))


class Omnigent(Case):
    def test_session_totals_and_cost_split(self):
        split = {"input_tokens": 300, "output_tokens": 100, "total_cost_usd": 4.0, "by_model": {
            "a": {"input_tokens": 100, "output_tokens": 50, "total_cost_usd": 1.5},
            "b": {"input_tokens": 150, "output_tokens": 30}, "c": {"input_tokens": 50, "output_tokens": 20}}}
        plain = {"input_tokens": 7, "output_tokens": 3, "cache_read_input_tokens": 90, "cache_creation_input_tokens": 5}
        insert = "INSERT INTO omnigent_conversation_metadata VALUES (0, ?, ?, ?)"
        path = self.database(
            "chat.db",
            """CREATE TABLE conversations (workspace_id INT, id TEXT, created_at INT, title TEXT,
                root_conversation_id TEXT);
            CREATE TABLE omnigent_conversation_metadata (workspace_id INT, id TEXT, session_usage BLOB, workspace TEXT);
            CREATE TABLE agent_configuration (workspace_id INT, conversation_id TEXT, model_override TEXT);
            CREATE TABLE conversation_labels (workspace_id INT, conversation_id TEXT, key TEXT, value TEXT);
            INSERT INTO conversations VALUES (0, 'root', 1783716327, 'top', 'root'), (0, 'kid', 1783716400, 'k', 'root'),
                (0, 'claude', 1783716400, 'c', 'claude'), (0, 'broken', 1783716400, 'b', 'broken');
            INSERT INTO conversation_labels VALUES (0, 'claude', 'omnigent.wrapper', 'claude-code-native-ui'),
                (0, 'claude', 'other', 'x'), (0, 'kid', 'omnigent.wrapper', 'codex-native-ui');
            INSERT INTO agent_configuration VALUES (0, 'kid', 'claude-opus-4-8');""",
            (insert, "root", b"\x00\x00" + json.dumps(split).encode(), "/work/proj"),
            (insert, "kid", json.dumps(plain), ""),
            (insert, "claude", json.dumps(plain), ""),  # Claude Code's own log has these requests.
            (insert, "broken", '{"input_tokens":', ""))
        root, kid = sorted(omnigent.parse(path), key=lambda s: s["id"], reverse=True)
        self.assertEqual({r[4]: (r[6], r[7]) for r in root["rows"]}, {
            "a": ([100, 50, 0, 0], [0, 1.5, 0, 0]), "b": ([150, 30, 0, 0], [0, 1.8, 0, 0]),
            "c": ([50, 20, 0, 0], [0, 0.7, 0, 0])})
        [row] = kid["rows"]
        self.assertEqual((row[2], row[4], row[6], row[7]), (1783716400, "claude-opus-4-8", [7, 3, 90, 5], None))
        self.assertEqual(kid["cwd"], "/work/proj")


class Shelley(Case):
    def test_usage_rows(self):
        usage = {"input_tokens": 100, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 30,
                 "output_tokens": 5, "cost_usd": 0.5, "model": "claude-x"}
        zero = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0}
        insert = "INSERT INTO messages VALUES ('c1', ?, ?, ?)"
        path = self.database(
            "shelley.db",
            """CREATE TABLE conversations (conversation_id TEXT, slug TEXT, cwd TEXT, model TEXT);
            CREATE TABLE messages (conversation_id TEXT, sequence_id INT, usage_data TEXT, created_at DATETIME);
            INSERT INTO conversations VALUES ('c1', 'slug', '/repo', 'conv-model');""",
            (insert, 1, json.dumps(zero), "2026-06-15 10:00:00"),
            (insert, 2, json.dumps(usage), "2026-06-15 10:00:05"),
            (insert, 3, json.dumps({"output_tokens": 9}), "2026-06-15T10:00:06Z"),
            (insert, 4, '{"output_tokens":', "2026-06-15T10:00:07Z"))
        [s] = shelley.parse(path)
        first, second = s["rows"]
        self.assertEqual(tokens(s["rows"]), [[100, 5, 30, 20], [0, 9, 0, 0]])
        self.assertEqual((first[2], first[4], first[7]), (utc(2026, 6, 15, 10, 0, 5), "claude-x", [0, 0.5, 0, 0]))
        self.assertEqual((second[2], second[4], second[7]), (utc(2026, 6, 15, 10, 0, 6), "conv-model", None))


class Evener(Case):
    def test_usage_switch_fork_and_partial_line(self):
        def entry(kind, **more):
            return {"kind": "entry", "turn": {"kind": kind, "timestamp": "2026-01-01T00:01:00Z", **more}}

        header = {"kind": "header", "format_version": 2, "session_id": "s", "model": "model-a",
                  "profile_id": "provider-a", "working_dir": "/repo"}
        answer = entry("ASSISTANT", response_model="response-model", usage={
            "input_tokens": 100, "output_tokens": 20, "cache_read_tokens": 30, "cache_write_tokens": 40,
            "cache_write_1h_tokens": 50, "reasoning_tokens": 10})
        question = entry("USER_INPUT", message={"content": [{"kind": "text", "text": "Question"}]})
        path = self.write("sessions/s.transcript.jsonl", header, question, answer,
                          '{"kind": "entry", "turn": ',  # Cut off by a crash.
                          entry("MODEL_SWITCH", model_switch={"new_model": "model-b", "new_provider": "provider-b"}),
                          entry("ASSISTANT", usage={"input_tokens": 2, "output_tokens": 3}))
        with open(path, "a") as fh:
            fh.write('{"kind": "entry", "turn": ')
        [s] = evener.parse(path)
        first, second = s["rows"]
        self.assertEqual(tokens(s["rows"]), [[100, 20, 30, 90], [2, 3, 0, 0]])
        self.assertEqual((first[3], first[4], first[8]), ("provider-a", "response-model", 50))
        self.assertEqual(second[3:5], ("provider-b", "model-b"))
        self.assertEqual(s["prompt"], "Question")
        fork = self.write("projects/p/sessions/f.transcript.jsonl", {**header, "session_id": "f"}, question, answer)
        self.assertEqual(evener.parse(fork)[0]["rows"][0][0], first[0])
        self.assertEqual(self.found(evener, EVENER_DIR=str(self.dir)),
                         ["projects/p/sessions/f.transcript.jsonl", "sessions/s.transcript.jsonl"])


class OpenCodeReview(Case):
    def test_prompt_tokens_include_the_cache(self):
        path = self.write(
            "repo/s.jsonl",
            {"type": "session_start", "sessionId": "s", "cwd": "/repo", "model": "m"},
            {"type": "llm_request", "uuid": "q", "taskType": "main_task", "timestamp": "2026-03-01T10:00:00Z"},
            {"type": "llm_response", "uuid": "r", "timestamp": "2026-03-01T10:00:01Z", "usage": {
                "prompt_tokens": 1000, "completion_tokens": 50, "cache_read_tokens": 600, "cache_write_tokens": 100}})
        [s] = opencodereview.parse(path)
        [row] = s["rows"]
        self.assertEqual((row[0], row[4], row[6]), ("r", "m", [300, 50, 600, 100]))
        self.assertEqual((s["id"], s["cwd"]), ("s", "/repo"))

    def test_a_line_written_twice_has_one_key(self):
        def reply(second):
            return {"type": "llm_response", "timestamp": f"2026-03-01T10:00:0{second}Z",
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        [s] = opencodereview.parse(self.write("repo/s.jsonl", {"type": "session_start", "sessionId": "s"},
                                              reply(1), reply(1), reply(2)))
        self.assertEqual(len(s["rows"]), 3)
        self.assertEqual(len(set(keys(s["rows"]))), 2)


class LingTai(Case):
    def test_ledger(self):
        path = self.write(
            "repo/.lingtai/a/logs/token_ledger.jsonl",
            {"source": "main", "ts": "2026-06-04T01:25:09Z", "input": 100, "output": 20, "thinking": 5,
             "cached": 10, "model": "gpt-5.5"},
            "{broken", {"ts": 1780536309, "input": 0, "output": 0}, {"ts": 1780536309, "input": 1, "output": 1})
        self.write("repo/.lingtai/a/.agent.json", {"agent_name": "Operator", "llm": {"model": "fallback"}})
        self.write("repo/.lingtai/a/daemons/em-1/logs/token_ledger.jsonl", {})
        self.write("global/registry.jsonl", {"path": str(self.dir / "repo")})
        self.write("global/brief/projects/p/meta.json", "{broken")
        with patch.object(lingtai_tui, "HOME", self.dir / "home"):
            self.assertEqual(self.found(lingtai_tui, LINGTAI_TUI_GLOBAL_DIR=str(self.dir / "global")),
                             ["repo/.lingtai/a/logs/token_ledger.jsonl"])
        [s] = lingtai_tui.parse(path)
        self.assertEqual(tokens(s["rows"]), [[90, 25, 10, 0], [1, 1, 0, 0]])
        self.assertEqual([r[4] for r in s["rows"]], ["gpt-5.5", "fallback"])
        self.assertEqual((s["cwd"], s["title"]), (str(self.dir / "repo"), "Operator"))


class QuickDesktop(Case):
    def test_metrics(self):
        path = self.write(
            "alpha/metrics/metrics-2026-07-14.jsonl",
            "{malformed", {"_aws": {"Timestamp": 1783987200000}},
            {"session_id": "a", "ToolName": "read_file", "ToolCallCount": 1},
            {"_aws": {"Timestamp": 1783987200123}, "session_id": "a", "Model": "claude-sonnet-4-5",
             "InputTokens": 120, "OutputTokens": 30, "CostUSD": 0.0042},
            {"session_id": "b", "Model": "claude-sonnet-4-5", "InputTokens": 40, "OutputTokens": 10})
        self.write("profiles.json", {"entries": [{"id": "alpha", "data_path": "alpha"}]})
        self.assertEqual(self.found(quickdesk, QUICKWORK_HOME=str(self.dir)), ["alpha/metrics/metrics-2026-07-14.jsonl"])
        a, b = quickdesk.parse(path)
        [first], [second] = a["rows"], b["rows"]
        self.assertEqual((a["id"], first[2], first[6], first[7]),
                         ("a", 1783987200.123, [120, 30, 0, 0], [0, 0.0042, 0, 0]))
        self.assertEqual((second[2], second[6], second[7]), (utc(2026, 7, 14), [40, 10, 0, 0], None))


if __name__ == "__main__":
    unittest.main()
