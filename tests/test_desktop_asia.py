import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from readers import (
    aside,
    bb,
    cherrystudio,
    codebuddy,
    dsh,
    empryo,
    jcode,
    junie,
    lmstudio,
    mcode,
    qoder,
    raven,
    reasonix,
    unsloth,
)

MS = 1_780_000_000_000
ISO = "2026-10-01T10:00:00Z"


def rows(sessions):
    return [r for one in sessions for r in one["rows"]]


def tokens(sessions):
    return [r[6] for r in rows(sessions)]


def keys(sessions):
    return {r[0] for r in rows(sessions)}


class DesktopAsia(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return str(path)

    def lines(self, name, *values):
        return self.write(name, "".join((v if isinstance(v, str) else json.dumps(v, separators=(",", ":"))) + "\n"
                                        for v in values))

    def sql(self, name, script, *inserts):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.executescript(script)
        for table, values in inserts:
            db.execute(f"insert into {table} values ({','.join('?' * len(values))})", values)
        db.commit()
        db.close()
        return str(path)

    def test_junie(self):
        usage = {"model": "claude-opus", "cost": 0.5, "inputTokens": 10, "cacheInputTokens": 30,
                 "cacheCreateTokens": 4, "outputTokens": 7}
        event = {"agentEvent": {"kind": "LlmResponseMetadataEvent", "modelUsage": [usage]}}
        path = self.lines(
            "session-261001-100000-ab/events.jsonl",
            {"kind": "UserPromptEvent", "prompt": "context and fix it", "presentablePrompt": "fix it"},
            {"kind": "SessionA2uxEvent", "event": event, "timestampMs": MS},
            {"kind": "AgentStateUpdatedEvent", "event": event, "timestampMs": MS})
        [out] = junie.parse(path)
        self.assertEqual(tokens([out]), [[10, 7, 30, 4]])
        self.assertEqual((out["prompt"], out["rows"][0][3], out["rows"][0][7]),
                         ("fix it", "anthropic", [0, 0.5, 0, 0]))

    def test_junie_takes_title_and_folder_from_the_last_line_of_the_index(self):
        def reply(**usage):
            return {"kind": "SessionA2uxEvent", "event": {"agentEvent": {
                "kind": "LlmResponseMetadataEvent", "modelUsage": [{"model": "claude-opus", **usage}]}}}

        path = self.lines("s1/events.jsonl", reply(inputTokens=5, cost=0), reply(inputTokens=5), '{"kind":"SessionA2uxEvent')
        self.lines("index.jsonl", {"sessionId": "s1", "projectDir": "/old", "taskName": "Old"},
                   {"sessionId": "s1", "projectDir": "/w", "taskName": "New"}, {"sessionId": "s2", "projectDir": "/x"})
        [out] = junie.parse(path)
        self.assertEqual((out["cwd"], out["title"]), ("/w", "New"))
        self.assertEqual([r[7] for r in out["rows"]], [[0, 0, 0, 0], None])
        self.assertEqual(out["rows"][0][2], Path(path).stat().st_mtime)  # The events have no time of their own.
        self.assertEqual(junie.beside(path), [self.root / "index.jsonl"])

    def usage_event(self, seq, kind, turn, step, out, **data):
        usage = {"inputTokens": 100, "outputTokens": out, "cacheReadTokens": 40, "cacheWriteTokens": 5,
                 "reasoningTokens": 3}
        if kind == "assistant/chunk":
            data["chunk"] = {"usage": usage}
        else:
            data["usage"] = usage
        return {"type": kind, "seq": seq, "time": MS, "data": {"turn": turn, "step": step, **data}}

    def test_dsh_counts_a_streamed_reply_once_and_a_retry_again(self):
        path = self.lines(
            "p/s1/session.jsonl",
            {"type": "session", "id": "s1", "cwd": "/w", "version": 0},
            {"type": "request/header", "seq": 0, "data": {"header": {"config": {"provider": "deepseek",
                                                                                 "model": "deepseek-chat"}}}},
            self.usage_event(1, "assistant/chunk", 0, 0, 10),
            self.usage_event(2, "assistant/message", 0, 0, 20),
            {"type": "llm/retry-started", "seq": 3, "data": {"turn": 0, "step": 0}},
            self.usage_event(4, "assistant/message", 0, 0, 30))
        out = dsh.parse(path)
        self.assertEqual(tokens(out), [[100, 20, 40, 5], [100, 30, 40, 5]])
        self.assertEqual({(r[3], r[4]) for r in rows(out)}, {("deepseek", "deepseek-chat")})

    def test_dsh_keeps_the_final_count_and_names_the_plan_behind_a_sign_in(self):
        path = self.lines(
            "p/s1/session.jsonl", {"type": "session", "id": "s1", "version": 0},
            {"type": "request/context", "seq": 0, "data": {"provider": "claude", "model": "claude-x"}},
            {"type": "session/title", "seq": 1, "data": {"title": "Plan"}},
            self.usage_event(2, "assistant/message", 0, 0, 20), self.usage_event(3, "assistant/chunk", 0, 0, 10))
        [out] = dsh.parse(path)
        self.assertEqual((tokens([out]), out["title"], out["rows"][0][3]), ([[100, 20, 40, 5]], "Plan", "anthropic"))

    def test_dsh_skips_what_a_fork_copied_and_older_generations(self):
        header = {"type": "session", "id": "s2", "version": 2}
        old = self.lines("p/s2/session.v1.jsonl", header, self.usage_event(1, "assistant/message", 0, 0, 1))
        new = self.lines("p/s2/session.v2.jsonl", header,
                         self.usage_event(1, "assistant/message", 0, 0, 11),
                         {"type": "session/end-seed", "seq": 2, "data": {"inherited": True}},
                         self.usage_event(3, "assistant/message", 1, 0, 22))
        self.assertEqual(dsh.parse(old), [])
        self.assertEqual(tokens(dsh.parse(new)), [[100, 22, 40, 5]])

    def test_jcode_journal_replaces_the_snapshot_copy(self):
        def reply(mid, **usage):
            return {"id": mid, "role": "assistant", "timestamp": ISO, "token_usage": usage}

        anthropic = {"input_tokens": 1200, "output_tokens": 300, "cache_read_input_tokens": 800,
                     "cache_creation_input_tokens": 50}
        path = self.write("session_a.json", {"id": "a", "provider_key": "claude-oauth@work", "model": "m",
                                             "messages": [reply("1", input_tokens=5, output_tokens=1)]})
        journal = self.lines("session_a.journal.jsonl", {"meta": {}, "append_messages": [
            reply("1", **anthropic), reply("2", input_tokens=1000, output_tokens=10, cache_read_input_tokens=400)]})
        out = jcode.parse(path)
        self.assertEqual(tokens(out), [[1200, 300, 800, 50], [600, 10, 400, 0]])
        self.assertEqual({r[3] for r in rows(out)}, {"anthropic"})
        self.assertEqual(jcode.READERS[0].beside(path), [Path(journal)])

    def test_jcode_takes_the_cache_out_of_the_whole_prompt_and_reads_the_metered_cost(self):
        def reply(mid, **more):
            return {"id": mid, "role": "assistant", "timestamp": ISO, "token_usage": {
                "prompt_tokens": 17244, "input_tokens": 17244, "output_tokens": 9, "cache_read_input_tokens": 17152,
                "cache_creation_input_tokens": 0, **more}}

        out = jcode.parse(self.write("session_a.json", {"id": "a", "provider_key": "openai-oauth", "model": "gpt-x", "messages": [
            reply("1", metered_cost_nanos=2_000_000), reply("2", metered_cost_nanos=2_000_000, partial=True), reply("3")]}))
        self.assertEqual(tokens(out), [[92, 9, 17152, 0]] * 3)
        self.assertEqual([r[7] for r in rows(out)], [[0, 0.002, 0, 0], None, None])

    def test_cherry_transcript_merges_copies_of_one_reply(self):
        def copy(output, **ids):
            usage = {"input_tokens": 100, "output_tokens": output, "cache_read_input_tokens": 60,
                     "cache_creation_input_tokens": 8, "cache_creation": {"ephemeral_1h_input_tokens": 3}}
            return {"type": "assistant", "timestamp": ISO, **ids,
                    "message": {"id": "msg", "model": "claude-sonnet", "usage": usage}}

        path = self.lines("t.jsonl", copy(1), copy(9, requestId="r1"), copy(9, requestId="r1"),
                          copy(4, requestId="r2"))
        out = rows(cherrystudio.parse(path))
        self.assertEqual([(r[0], r[6][1]) for r in out], [("r1", 1), ("r1", 9), ("r1", 9), ("r2", 4)])
        self.assertEqual((out[0][6], out[0][8]), ([100, 1, 60, 8], 3))

    def test_cherry_database_of_an_older_version_has_no_usage(self):
        self.assertEqual(rows(cherrystudio.parse(self.sql("cherrystudio.sqlite", "create table message (id)"))), [])

    def test_cherry_database_takes_the_cache_out_and_leaves_agents_to_the_transcripts(self):
        path = self.sql(
            "cherrystudio.sqlite",
            "create table ai_usage_record (id, record_kind, message_kind, provider_id, model_id, input_tokens,"
            " output_tokens, cache_read_tokens, cache_write_tokens, cost, cost_currency, created_at)",
            ("ai_usage_record", ("1", "invocation", "chat", "deepseek", "d", 1000, 200, 600, 100, 0.01, "USD", MS)),
            ("ai_usage_record", ("2", "invocation", "agent-session", "deepseek", "d", 5, 5, 0, 0, 0, "USD", MS)),
            ("ai_usage_record", ("3", "invocation", "chat", "x", "d", 10, 1, 0, 0, 7.0, "CNY", MS)))
        out = cherrystudio.parse(path)
        self.assertEqual(tokens(out), [[300, 200, 600, 100], [10, 1, 0, 0]])
        self.assertEqual([r[7] for r in rows(out)], [[0, 0.01, 0, 0], None])

    def test_lmstudio(self):
        reply = {"id": "chatcmpl-1", "model": "qwen3", "usage": {
            "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
            "prompt_tokens_details": {"cached_tokens": 30}}}
        log = f"[2026-10-01 10:00:00][INFO] Generated prediction: {json.dumps(reply, indent=2)}\n"
        out = lmstudio.parse(self.write("1.log", log + log))
        self.assertEqual(tokens(out), [[70, 20, 30, 0], [70, 20, 30, 0]])
        self.assertEqual(keys(out), {"chatcmpl-1"})  # The same reply logged twice has one key.
        self.assertEqual(rows(out)[0][4], "qwen3")

    def test_unsloth(self):
        usage = {"promptTokens": 100, "completionTokens": 20, "cachedTokens": 40, "cacheWriteTokens": 10,
                 "totalTokens": 120}
        meta = {"contextUsage": usage, "responseDetails": {"providerType": "local", "responseModelId": "llama"}}
        path = self.sql(
            "studio.db",
            "create table chat_threads (id, model_id); create table chat_messages"
            " (id, thread_id, role, created_at, metadata_json); create table api_usage_events"
            " (id, created_at, model, prompt_tokens, completion_tokens, total_tokens)",
            ("chat_messages", ("m1", "t", "assistant", 1_780_000_000, json.dumps(meta))),
            ("chat_messages", ("m2", "t", "assistant", 1_780_000_000, '{"contextUsage":')),
            ("api_usage_events", ("e1", 1_780_000_000, "llama", 7, 3, 10)))
        out = unsloth.parse(path)
        self.assertEqual(tokens(out), [[50, 20, 40, 10], [7, 3, 0, 0]])
        self.assertEqual([r[7] for r in rows(out)], [[0, 0, 0, 0]] * 2)

    def test_mcode_snapshot_repeats_the_log(self):
        day = "2026/10/01/10-00-00-000-session_x"
        usage = {"input": 100, "output": 25, "cacheRead": 200, "cacheWrite": 5, "totalTokens": 9999}
        call = {"message_id": "m1", "turn_id": "t1", "message": {"role": "assistant", "model": "MiniMax-M2",
                                                                 "timestamp": MS, "usage": usage}}
        current = self.lines(f"{day}/messages.jsonl", call)
        kept = self.lines(f"{day}/snapshots/g1.jsonl", call)
        [out] = mcode.parse(current)
        self.assertEqual((out["id"], tokens([out])), ("x", [[100, 25, 200, 5]]))
        self.assertEqual(keys([out]), keys(mcode.parse(kept)))

    def test_mcode_fork_copies_calls_but_plain_numbers_are_new_ones(self):
        def session(name, *ids):
            return self.lines(f"2026/10/01/1-session_{name}/messages.jsonl", *(
                {"message_id": i, "message": {"role": "assistant", "model": "m", "timestamp": MS, "usage": {"input": 5}}}
                for i in ids))

        first, fork = (keys(mcode.parse(session(name, "msg-a", "1"))) for name in ("x", "y"))
        self.assertEqual({key[0] for key in first & fork}, {"msg-a"})

    def test_mcode_older_layout_counts_until_the_new_log_exists(self):
        day = "2026/10/01/1-session_x"
        message = {"role": "assistant", "model": "m", "timestamp": MS, "usage": {"input": 5, "output": 1}}
        old = self.write(f"{day}/snapshot.json", {"piHistory": [message, message | {"usage": {"totalTokens": 900}}]})
        self.assertEqual(tokens(mcode.parse(old)), [[5, 1, 0, 0]])
        [current] = mcode.beside(old)
        self.lines(current.relative_to(self.root))
        self.assertEqual(mcode.parse(old), [])

    def test_raven_skips_the_delegated_copy_and_keeps_equal_calls(self):
        call = {"ts": ISO, "schema_version": 2, "model": "gpt-5", "input_tokens": 60, "output_tokens": 40,
                "cache_read_tokens": 30, "cache_write_tokens": 10, "reasoning_tokens": 10, "cost_usd": 0.2,
                "session_key": "p"}
        copy = call | {"root_session_key": "p", "session_key": "p:subagent:1", "finish_reason": None}
        path = self.lines("usage-2026-10-01.jsonl", call, call, copy, call | {"_type": "tool_call"},
                          call | {"schema_version": 3}, "{")
        out = raven.parse(path)
        self.assertEqual(tokens(out), [[60, 40, 30, 10]] * 2)
        self.assertEqual(len(keys(out)), 2)

    def test_aside_takes_the_route_out_of_the_provider(self):
        usage = {"input": 10, "output": 5, "cacheRead": 3, "cacheWrite": 2, "cacheWrite1h": 9, "reasoning": 4,
                 "cost": {"total": 0.1}}
        message = {"role": "assistant", "model": "claude-opus", "provider": "ai-gateway", "responseId": "r",
                   "timestamp": MS, "usage": usage}
        log = self.lines("acc/sessions/s/messages.jsonl", message)
        db = self.sql("acc/bayside.sqlite", "create table bayside_events (session, seq, at, kind, body)",
                      ("bayside_events", ("s", 1, MS, "message", json.dumps({"message": message}))))
        out = aside.parse(log)
        self.assertEqual(tokens(out), [[10, 5, 3, 2]])
        self.assertEqual((rows(out)[0][3], rows(out)[0][8]), ("anthropic", 2))
        self.assertEqual(keys(aside.parse(db)), keys(out))
        self.assertEqual(aside.parse(self.sql("new/bayside.sqlite", "create table settings (name)")), [])

    def test_bb_takes_the_cache_and_reasoning_apart_and_skips_mirrored_threads(self):
        def event(thread, seq, last, **more):
            data = {"tokenUsage": {"last": last, "total": {}, **more}}
            return "events", (thread, "turn" + str(seq), seq, "thread/tokenUsage/updated", json.dumps(data), MS)

        inside = {"inputTokens": 100, "outputTokens": 20, "cacheReadInputTokens": 60, "reasoningOutputTokens": 5,
                  "totalTokens": 120}
        outside = {"inputTokens": 40, "outputTokens": 20, "cachedInputTokens": 60, "reasoningOutputTokens": 5,
                   "totalTokens": 125}
        path = self.sql(
            "bb.db",
            "create table threads (id, provider_id, project_id, model_override, title);"
            " create table events (thread_id, turn_id, sequence, type, data, created_at)",
            ("threads", ("t", "pi", "p", "gpt-5", "Title")),
            ("threads", ("c", "codex", "p", "gpt-5", "Mirror")),
            event("t", 1, inside), event("t", 2, outside), event("c", 3, inside),
            event("t", 4, {"inputTokens": 1, "outputTokens": 1, "cacheWriteInputTokens": 8, "totalTokens": 10},
                  promptCacheTtlMs=3_600_000))
        out = bb.parse(path)
        self.assertEqual(tokens(out), [[40, 20, 60, 0], [40, 25, 60, 0], [1, 1, 0, 8]])
        self.assertEqual([r[8] for r in rows(out)], [0, 0, 8])

    def test_empryo(self):
        call = {"ts": MS, "modelId": "anthropic/claude-x", "provider": "anthropic", "input": 100, "output": 20,
                "cacheRead": 60, "cacheWrite": 10, "cost": 0}
        out = empryo.parse(self.lines("usage-1.jsonl", call, call))
        self.assertEqual(tokens(out), [[30, 20, 60, 10]] * 2)
        self.assertEqual(len(keys(out)), 2)
        self.assertEqual((rows(out)[0][4], rows(out)[0][7]), ("claude-x", None))

    def test_reasonix_skips_the_turn_summary(self):
        call = {"ts": ISO, "model": "deepseek/deepseek/v4", "prompt": 100, "completion": 20, "cache_hit": 70,
                "total": 120, "requests": 1}
        out = reasonix.parse(self.lines("s.jsonl", call, call | {"turn": True}))
        self.assertEqual(tokens(out), [[30, 20, 70, 0]])
        self.assertEqual(rows(out)[0][3:5], ("deepseek", "deepseek/v4"))

    def test_qoder_streamed_copies_share_a_key(self):
        def copy(output, **more):
            return {"type": "assistant", "timestamp": ISO, **more, "message": {
                "id": "m", "model": "qwen3-max", "usage": {
                    "input_tokens": 1200, "output_tokens": output, "cache_read_input_tokens": 800,
                    "cache_creation_input_tokens": 100, "cache_creation": {"ephemeral_1h_input_tokens": 50}}}}

        out = qoder.parse(self.lines("s.jsonl", copy(40), copy(350), copy(9, isApiErrorMessage=True)))
        self.assertEqual(tokens(out), [[1200, 40, 800, 100], [1200, 350, 800, 100]])
        self.assertEqual((keys(out), rows(out)[0][8]), ({"m"}, 50))
        self.assertEqual(qoder.parse(self.lines("s.checkpoints.jsonl", copy(40))), [])

    def test_qoder_managed_models_hide_the_cache_in_the_input_and_their_name_in_the_question(self):
        def reply(mid):
            return {"type": "assistant", "timestamp": ISO, "message": {"id": mid, "model": "auto", "usage": {
                "input_tokens": 100000, "output_tokens": 50, "cache_read_input_tokens": 97500, "context_usage_ratio": 0.5}}}

        out = qoder.parse(self.lines(
            "s.jsonl", {"type": "runtime-config", "sessionId": "s", "model": "gfmodel"}, reply("a"),
            {"type": "user", "businessModelKey": "qwen3.8-max", "message": {"role": "user", "content": "go on"}}, reply("b")))
        self.assertEqual(tokens(out), [[2500, 50, 97500, 0]] * 2)
        self.assertEqual([r[4] for r in rows(out)], ["gfmodel", "qwen3.8-max"])

    def test_codebuddy_steps_openai_cache_and_repeats(self):
        def part(kind, step, raw):
            return {"type": kind, "role": "assistant", "sessionId": "s", "timestamp": MS,
                    "providerData": {"conversationRequestId": "q", "messageId": "m", "stepSeq": step,
                                     "model": "glm-5", "rawUsage": raw}}

        first = {"prompt_tokens": 1000, "completion_tokens": 120, "cache_read_input_tokens": 600,
                 "cache_creation_input_tokens": 100, "completion_thinking_tokens": 40}
        second = {"prompt_tokens": 0, "completion_tokens": 15, "cache_read_input_tokens": 80}
        path = self.lines("s.jsonl", part("reasoning", 1, first), part("message", 1, first),
                          part("message", 2, second))
        out = [codebuddy.transcript(path, "codebuddy")]
        self.assertEqual(tokens(out), [[300, 120, 600, 100], [0, 15, 80, 0]])

    def test_codebuddy_extension_log(self):
        usage = {"inputTokens": 140732, "outputTokens": 635, "totalTokens": 141367, "cacheTokens": 76032,
                 "cachedWriteTokens": 0, "cachedMissTokens": 64700}
        path = self.lines(
            "a.log", "[2026/7/1 16:56:01.100] [info] [CraftInvokableAgent] [a1] Model prepared: Kimi (kimi-k2)",
            f"[2026/7/1 16:56:09.000] [info] [AgentReporter] [a1] Agent execution successful with usage: "
            f"{json.dumps(usage)}")
        out = [codebuddy.extension_log(path)]
        self.assertEqual(tokens(out), [[64700, 635, 76032, 0]])
        self.assertEqual(rows(out)[0][4], "kimi-k2")

    def test_workbuddy_copy_in_a_new_session_has_the_same_key(self):
        def reply(session):
            return {"id": "a1", "type": "message", "role": "assistant", "sessionId": session, "timestamp": MS,
                    "providerData": {"messageId": "m", "model": "gpt-5", "usage": {
                        "inputTokens": 60, "outputTokens": 9, "cacheReadInputTokens": 5}}}

        first = codebuddy.transcript(self.lines("a.jsonl", reply("a")), "workbuddy")
        second = codebuddy.transcript(self.lines("b.jsonl", reply("b")), "workbuddy")
        self.assertEqual(tokens([first]), [[60, 9, 5, 0]])
        self.assertEqual(keys([first]), keys([second]))


if __name__ == "__main__":
    unittest.main()
