import glob
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from readers import amp, codebuff, commandcode, devin, droid, grok, kiro, muse, warp


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, data):
        """A .jsonl name gets one item per line."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(map(json.dumps, data)) if name.endswith(".jsonl") else json.dumps(data)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def sqlite(self, name, schema, inserts):
        path = self.root / name
        db = sqlite3.connect(path)
        db.executescript(schema)
        for table, values in inserts:
            db.execute(f"insert into {table} values ({','.join('?' * len(values))})", values)
        db.commit()
        db.close()
        return str(path)


def rows(sessions):
    """(provider, model, tokens, cost) of every row."""
    return [(r[3], r[4], r[6], r[7]) for s in sessions for r in s["rows"]]


def keys(sessions):
    return [r[0] for s in sessions for r in s["rows"]]


def grok_usage(prompt, output, read, ticks, **extra):
    usage = {"inputTokens": prompt, "outputTokens": output, "cachedReadTokens": read, "reasoningTokens": 5,
             "costUsdTicks": ticks, **extra}
    return {**usage, "modelUsage": {"grok-build": usage}}


def grok_turn(second, prompt_id, usage):
    return {"method": "session/update",
            "params": {"update": {"sessionUpdate": "turn_completed", "prompt_id": prompt_id, "usage": usage},
                       "_meta": {"eventId": "event-1", "agentTimestampMs": 1_786_724_773_000 + second * 1000}}}


class Grok(Case):
    def test_cache_and_reasoning_are_inside_and_a_repeated_turn_replaces_the_first(self):
        path = self.write("sessions/%2Fw/s1/updates.jsonl",
                          [grok_turn(1, "p1", grok_usage(100, 10, 40, 1_000_000_000)),
                           grok_turn(2, "p1", grok_usage(1000, 50, 600, 2_000_000_000, cacheCreationTokens=100))])
        parsed = grok.parse(path)
        self.assertEqual(rows(parsed), [("xai", "grok-build", [300, 50, 600, 100], [0, 0.2, 0, 0])])
        self.assertEqual(parsed[0]["cwd"], "/w")
        self.assertEqual(parsed[0]["rows"][0][2], 1_786_724_775)

    def test_a_partial_cost_is_not_used(self):
        path = self.write("sessions/w/s1/updates.jsonl",
                          [grok_turn(1, "p1", grok_usage(100, 10, 0, 5, usageIsIncomplete=True))])
        self.assertEqual(rows(grok.parse(path)), [("xai", "grok-build", [100, 10, 0, 0], None)])

    def test_a_subagent_is_taken_off_the_turn_that_holds_it(self):
        parent = self.write("sessions/w/parent/updates.jsonl",
                            [{"params": {"update": {"sessionUpdate": "subagent_spawned", "child_session_id": "child"}}},
                             grok_turn(9, "p1", grok_usage(1500, 30, 400, 5_000_000_000))])
        child = self.write("sessions/other/child/updates.jsonl",
                           [grok_turn(5, "h1", grok_usage(500, 10, 100, 2_000_000_000))])
        self.assertEqual(rows(grok.parse(parent)), [("xai", "grok-build", [700, 20, 300, 0], [0, 0.3, 0, 0])])
        self.assertEqual(rows(grok.parse(child)), [("xai", "grok-build", [400, 10, 100, 0], [0, 0.2, 0, 0])])

    def test_a_subagent_that_finished_later_is_left_alone(self):
        parent = self.write("sessions/w/parent/updates.jsonl",
                            [{"params": {"update": {"sessionUpdate": "subagent_spawned", "child_session_id": "child"}}},
                             grok_turn(2, "p1", grok_usage(1500, 30, 0, 0))])
        self.write("sessions/w/child/updates.jsonl", [grok_turn(5, "h1", grok_usage(500, 10, 0, 0))])
        self.assertEqual(rows(grok.parse(parent))[0][2], [1500, 30, 0, 0])

    def test_a_build_is_named_as_it_is_sold_and_takes_the_cost_of_the_turn(self):
        usage = {"inputTokens": 100, "outputTokens": 10, "costUsdTicks": 3_000_000_000,
                 "modelUsage": {"grok-4.7-build": {"inputTokens": 100, "outputTokens": 10}}}
        path = self.write("sessions/w/s1/updates.jsonl", [grok_turn(1, "p1", usage)])
        self.assertEqual(rows(grok.parse(path)), [("xai", "grok-4.7", [100, 10, 0, 0], [0, 0.3, 0, 0])])
        self.assertEqual(grok.beside(path), [self.root / "sessions/w/s1/summary.json"])


class Kiro(Case):
    def test_cli_credits_are_the_cost_when_no_tokens_are_logged(self):
        turns = [{"input_token_count": 0, "output_token_count": 0, "end_timestamp": 1_770_983_427,
                  "metering_usage": [{"value": 2.0, "unit": "credit"}, {"value": 9, "unit": "other"}]},
                 {"input_token_count": 120, "output_token_count": 30, "cache_read_input_token_count": 7,
                  "cache_write_input_token_count": 3, "end_timestamp": 1_770_983_500}]
        path = self.write("cli/s.json", {"session_id": "s", "cwd": "/w", "session_state": {
            "rts_model_state": {"model_info": {"model_id": "claude-sonnet-4.5"}},
            "conversation_metadata": {"user_turn_metadatas": turns}}})
        self.assertEqual(rows(kiro.parse_cli(path)),
                         [("kiro", "claude-sonnet-4-5", [0, 0, 0, 0], [0, 0.08, 0, 0]),
                          ("kiro", "claude-sonnet-4-5", [120, 30, 7, 3], None)])
        self.assertEqual(kiro.cli_log(path), [path.replace(".json", ".jsonl")])

    def test_database_shares_the_conversation_credits_between_its_turns(self):
        history = [{"request_metadata": {"request_start_timestamp_ms": 1_770_983_427_000,
                                         "token_usage": {"input_tokens": 60, "output_tokens": 10,
                                                         "cache_read_input_tokens": 5, "reasoning_tokens": 5}}},
                   {"request_metadata": {"input_tokens": 10, "output_tokens": 10}}]
        value = json.dumps({"model_info": {"model_id": "m"}, "history": history,
                            "user_turn_metadata": {"usage_info": [{"value": 10, "unit": "credit"}]}})
        path = self.sqlite("data.sqlite3", "create table conversations_v2 (key, conversation_id, value, created_at)",
                           [("conversations_v2", ("/w", "c", value, 1_770_983_000_000))])
        got = rows(kiro.parse_cli(path))
        self.assertEqual([r[2] for r in got], [[60, 15, 5, 0], [10, 10, 0, 0]])
        self.assertEqual([round(r[3][1], 6) for r in got], [0.32, 0.08])

    def test_database_without_counts_dates_the_credits_by_the_conversation(self):
        value = json.dumps({"history": [], "user_turn_metadata": {"usage_info": [{"value": 10, "unit": "credit"}]}})
        path = self.sqlite("data.sqlite3", "create table conversations_v2 (key, conversation_id, value, created_at)",
                           [("conversations_v2", ("/w", "c", value, 1_770_983_000_000))])
        parsed = kiro.parse_cli(path)
        self.assertEqual(rows(parsed), [("kiro", "auto", [0, 0, 0, 0], [0, 0.4, 0, 0])])
        self.assertEqual(parsed[0]["rows"][0][2], 1_770_983_000)

    def test_ide_takes_the_last_summary_of_a_turn(self):
        self.write("h/sess_1/session.json", {"id": "sess_1", "modelId": "auto"})
        summary = lambda n, **ident: {"timestamp": "2026-07-01T10:00:00Z", "payload": {
            "type": "usage_summary", "promptTurnSummaries": [{"unit": "credit", "usage": n}], **ident}}
        path = self.write("h/sess_1/messages.jsonl",
                          [summary(1, executionId="e"), summary(3, executionId="e"), {"payload": {"type": "turn_end"}},
                           summary(5), {"payload": {"type": "turn_end"}}, summary(5)])
        self.assertEqual([round(r[3][1], 6) for r in rows(kiro.parse_ide(path))], [0.12, 0.2, 0.2])
        self.assertEqual(kiro.ide_details(path), [str(self.root / "h/sess_1/session.json")])

    def test_older_ide_turns_log_credits_too(self):
        path = self.root / "exec-1"
        path.write_text(json.dumps({
            "executionId": "exec-1", "chatSessionId": "chat", "startTime": 1_777_333_000_000,
            "usageSummary": [{"usage": 0.5, "unit": "credit"}, {"usage": 1.0, "unit": "credit"}]}))
        parsed = kiro.parse_ide(str(path))
        self.assertEqual(rows(parsed), [("kiro", "auto", [0, 0, 0, 0], [0, 0.06, 0, 0])])
        self.assertEqual(parsed[0]["id"], "chat")


class Droid(Case):
    def test_thinking_is_added_to_output_and_the_model_name_is_cleaned(self):
        path = self.write("p/abc.settings.json", {
            "model": "custom:Claude-Opus-4.5-[Proxy]-0", "providerLock": "factory",
            "providerLockTimestamp": "2020-01-01T00:00:00Z",
            "tokenUsage": {"inputTokens": 100, "outputTokens": 20, "thinkingTokens": 5,
                           "cacheReadTokens": 300, "cacheCreationTokens": 40}})
        os.utime(path, (1_780_000_000, 1_780_000_000))
        parsed = droid.parse(path)
        self.assertEqual(rows(parsed), [("anthropic", "claude-opus-4-5", [100, 25, 300, 40], None)])
        self.assertEqual(parsed[0]["rows"][0][2], 1_780_000_000)

    def test_the_total_is_split_over_the_replies_of_every_day_and_model(self):
        path = self.write("p/s.settings.json", {"model": "claude-opus-4.5", "providerLock": "factory", "tokenUsage": {
            "inputTokens": 10, "outputTokens": 7}})
        reply = lambda ident, day, **more: {"type": "message", "id": ident, "timestamp": f"2026-07-0{day}T10:00:00Z",
                                            "message": {"role": "assistant", **more}}
        self.write("p/s.jsonl", [{"type": "session_start", "cwd": "/w"}, reply("a", 1, modelId="glm-5.3"), reply("b", 2),
                                 reply("c", 3, modelId="gpt-5.5")])
        parsed = droid.parse(path)
        self.assertEqual(rows(parsed), [("factory", "glm-5.3", [5, 3, 0, 0], None), ("openai", "gpt-5.5", [5, 4, 0, 0], None)])
        self.assertEqual([r[2] for r in parsed[0]["rows"]], [1_782_900_000, 1_783_072_800])
        self.assertEqual(droid.transcript(path), [str(self.root / "p/s.jsonl")])

    def test_the_router_names_the_model_it_picked(self):
        path = self.write("p/s.settings.json", {"model": "auto", "effectiveFactoryRouterModel": {"modelId": "gpt-5.5"},
                                                "providerLock": "factory", "tokenUsage": {"inputTokens": 1}})
        self.assertEqual(rows(droid.parse(path)), [("openai", "gpt-5.5", [1, 0, 0, 0], None)])

    def test_a_subagent_is_counted_once_by_the_session_that_started_it(self):
        parent = self.write("p/parent.settings.json", {"model": "gpt-5.5", "tokenUsage": {"inputTokens": 10},
                            "childInclusiveTokenUsageBySessionId": {"child": {"inputTokens": 7}, "idle": {}}})
        child = self.write("p/child.settings.json", {"model": "gpt-5.5", "tokenUsage": {"inputTokens": 7}})
        self.write("p/child.jsonl", [{"type": "session_start", "id": "child", "callingSessionId": "parent"}])
        self.assertEqual([r[2][0] for r in rows(droid.parse(parent))], [10, 7])
        self.assertEqual(droid.parse(child), [])

    def test_copies_of_one_session_share_a_key(self):
        data = {"model": "gpt-5", "tokenUsage": {"inputTokens": 1}}
        first, second = self.write("a/x.settings.json", data), self.write("b/x.settings.json", data)
        self.assertEqual(keys(droid.parse(first)), keys(droid.parse(second)))


class Amp(Case):
    def test_ledger_counts_with_cache_counts_from_the_billed_message(self):
        path = self.write("threads/t.json", {
            "id": "thread-a",
            "messages": [{"role": "assistant", "messageId": 2,
                          "usage": {"inputTokens": 999, "outputTokens": 999,
                                    "cacheCreationInputTokens": 20, "cacheReadInputTokens": 10}}],
            "usageLedger": {"events": [{"id": "e", "timestamp": "2026-05-01T01:02:03.000Z",
                                        "model": "claude-sonnet-4-20250514", "credits": 1.25,
                                        "tokens": {"input": 100, "output": 50}, "toMessageId": 2}]}})
        self.assertEqual(rows(amp.parse(path)),
                         [("anthropic", "claude-sonnet-4-20250514", [100, 50, 10, 20], [0, 0.0125, 0, 0])])

    def test_a_reply_that_the_ledger_leaves_out_is_counted(self):
        """A cancelled reply is like this in real threads. Amp charges nothing for it."""
        path = self.write("threads/t.json", {
            "id": "t", "created": 1_780_000_000_000, "env": {"initial": {"trees": [{"uri": "file:///my%20app"}]}},
            "messages": [{"role": "assistant", "messageId": 5, "state": {"type": "cancelled"}, "usage": {
                "model": "claude-x", "inputTokens": 14, "outputTokens": 22, "cacheReadInputTokens": 9, "credits": 0}}],
            "usageLedger": {"events": [{"id": "e", "timestamp": "2026-05-01T01:02:03.000Z", "model": "claude-x",
                                        "tokens": {"input": 1, "output": 2}, "credits": 1, "toMessageId": 2}]}})
        parsed = amp.parse(path)
        self.assertEqual(rows(parsed), [("anthropic", "claude-x", [1, 2, 0, 0], [0, 0.01, 0, 0]),
                                        ("anthropic", "claude-x", [14, 22, 9, 0], [0, 0, 0, 0])])
        self.assertEqual(parsed[0]["cwd"], "/my app")

    def test_messages_are_used_without_a_ledger(self):
        path = self.write("threads/t.json", {"id": "t", "usageLedger": {}, "messages": [
            {"role": "assistant", "usage": {"model": "gpt-5", "inputTokens": 10, "outputTokens": 178,
                                            "timestamp": "2026-01-19T11:42:10.652Z"}}]})
        self.assertEqual(rows(amp.parse(path)), [("openai", "gpt-5", [10, 178, 0, 0], None)])


class Codebuff(Case):
    CHAT = "manicode/projects/app/chats/2026-05-01T10-00-00.000Z"

    def test_cached_prompt_tokens_come_off_input_and_logged_credits_are_the_cost(self):
        path = self.write(f"{self.CHAT}/chat-messages.json", [
            {"id": "a", "variant": "ai", "metadata": {"model": "gpt-5", "usage": {
                "prompt_tokens": 100, "completion_tokens": 8, "prompt_tokens_details": {"cached_tokens": 60}}}},
            {"id": "b", "variant": "ai", "metadata": {"model": "claude-x", "usage": {
                "inputTokens": 100, "outputTokens": 8, "cacheReadInputTokens": 60}}, "credits": 4},
            {"id": "c", "variant": "ai", "credits": 250},
            {"id": "d", "variant": "ai"}])
        self.assertEqual(rows(codebuff.parse(path)),
                         [("openai", "gpt-5", [40, 8, 60, 0], None),
                          ("anthropic", "claude-x", [100, 8, 60, 0], [0, 0.04, 0, 0]),
                          ("codebuff", "unknown", [0, 0, 0, 0], [0, 2.5, 0, 0])])

    def test_run_state_counts_only_its_newest_reply(self):
        reply = lambda n: {"role": "assistant", "providerOptions": {"codebuff": {"usage": {
            "inputTokens": n, "outputTokens": 1}}}}
        path = self.write(f"{self.CHAT}/chat-messages.json", [
            {"id": "a", "variant": "ai", "metadata": {"runState": {"sessionState": {
                "mainAgentState": {"messageHistory": [reply(5), reply(9)]}}}}}])
        self.assertEqual(rows(codebuff.parse(path))[0][2], [9, 1, 0, 0])

    def test_a_reply_has_only_a_clock_time_and_the_model_of_the_users_own_key(self):
        run = {"inference": {"source": "byok", "model": "gpt-5.5"}, "sessionState": {
            "mainAgentState": {"agentType": "base2"}}}
        path = self.write(f"{self.CHAT}/chat-messages.json", [
            {"id": "a", "variant": "ai", "timestamp": "03:04 PM", "credits": 10, "metadata": {"runState": run}}])
        parsed = codebuff.parse(path)
        self.assertEqual(rows(parsed), [("openai", "gpt-5.5", [0, 0, 0, 0], [0, 0.1, 0, 0])])
        self.assertEqual(parsed[0]["rows"][0][2], 1_777_629_600)

    def test_an_older_version_logs_credits_only_for_the_last_prompt(self):
        path = self.write(f"{self.CHAT}/chat-messages.json", [{"id": "a", "variant": "ai"}])
        run = self.write(f"{self.CHAT}/run-state.json", {"sessionState": {
            "fileContext": {"cwd": "/w/app"}, "mainAgentState": {"agentType": "base2-deepseek", "creditsUsed": 42}}})
        parsed = codebuff.parse(path)
        self.assertEqual(rows(parsed), [("deepseek", "base2-deepseek", [0, 0, 0, 0], [0, 0.42, 0, 0])])
        self.assertEqual(parsed[0]["cwd"], "/w/app")
        self.assertEqual(codebuff.run_file(path), [run])

    def test_freebuff_desktop(self):
        usage = {"inputTokens": 1000, "cachedInputTokens": 700, "cacheCreationInputTokens": 50,
                 "outputTokens": 40, "reasoningOutputTokens": 15}
        message = lambda seq, **metrics: ("messages", ("t", seq, "assistant", "[]", json.dumps(metrics),
                                                       1_780_000_000_000))
        path = self.sqlite(
            "desktop-v2.db",
            "create table threads (id, project_path, title, model, harness_state);"
            "create table messages (thread_id, seq, role, parts_json, metrics_json, ts)",
            [("threads", ("t", "/w", "New thread", "gpt-5", None)),
             message(1, usage=usage, costUsd=0.5),
             message(2, usage=usage, usageIncomplete=True)])
        self.assertEqual(rows(codebuff.desktop_parse(path)),
                         [("openai", "gpt-5", [300, 40, 700, 50], [0, 0.5, 0, 0])])


class Warp(Case):
    def parsed(self, **usage):
        path = self.sqlite(
            "warp.sqlite",
            "create table agent_conversations (conversation_id, conversation_data, last_modified_at);"
            "create table ai_queries (conversation_id, start_ts, input, working_directory)",
            [("agent_conversations", ("c", json.dumps({"conversation_usage_metadata": usage}), "2026-05-01 10:00:00"))])
        return warp.parse(path)

    def test_credits_are_the_cost_when_no_cents_are_logged(self):
        parsed = self.parsed(credits_spent=15, token_usage=[{"model_id": "Claude Haiku 4.5", "warp_tokens": 51385}])
        self.assertEqual(rows(parsed), [("anthropic", "claude-haiku-4-5", [51385, 0, 0, 0], [0, 0.2, 0, 0])])

    def test_a_charge_without_token_counts_is_kept(self):
        self.assertEqual(rows(self.parsed(total_billed_cost_in_cents=50)), [("warp", "unknown", [0, 0, 0, 0], [0, 0.5, 0, 0])])

    def test_model_totals_share_the_logged_cents(self):
        parsed = self.parsed(
            token_usage=[{"model_id": "GPT-5.3 Codex (medium reasoning)", "warp_tokens": 200, "byok_tokens": 100},
                         {"model_id": "claude-x", "warp_tokens": 100}],
            total_charged_usage={"input_cost_in_cents": 30, "output_cost_in_cents": 10}, total_billed_cost_in_cents=999)
        got = rows(parsed)
        self.assertEqual([r[:3] for r in got],
                         [("openai", "gpt-5.3-codex", [300, 0, 0, 0]), ("anthropic", "claude-x", [100, 0, 0, 0])])
        self.assertEqual([round(r[3][1], 6) for r in got], [0.3, 0.1])
        self.assertEqual(parsed[0]["rows"][0][2], 1_777_629_600)


class Devin(Case):
    def test_database_and_log_name_a_request_alike_and_keep_cache_apart(self):
        metadata = {"request_id": "r1", "generation_model": "MODEL_PRIVATE_1",
                    "metrics": {"input_tokens": 10, "output_tokens": 4, "cache_read_tokens": 900,
                                "cache_creation_tokens": 3}}
        chat = {"role": "assistant", "metadata": metadata}
        db = self.sqlite(
            "sessions.db",
            "create table sessions (id, working_directory, model, title);"
            "create table message_nodes (session_id, node_id, chat_message, created_at)",
            [("sessions", ("s", "/w", "claude-x", "T")), ("message_nodes", ("s", 1, json.dumps(chat), 1_800_000_000))])
        self.write("sessions/s/meta.json", {"id": "s", "model": "claude-x"})
        log = self.write("sessions/s/log.jsonl",
                         [{"kind": "node", "at": 1_800_000_000.5, "node": {"id": 1, "message": {"role": "assistant"}}},
                          {"kind": "node", "at": 1_800_000_000.5, "node": {"id": 1, "message": chat}}])
        from_db, from_log = devin.parse(db), devin.parse(log)
        expected = [("anthropic", "claude-x", [10, 4, 900, 3], None)]
        self.assertEqual(rows(from_db), expected)
        self.assertEqual(rows(from_log), expected)
        self.assertEqual(keys(from_db), keys(from_log))
        self.assertEqual(from_db[0]["rows"][0][2], 1_800_000_000)
        self.assertEqual(from_log[0]["rows"][0][2], 1_800_000_000.5)
        self.assertEqual(devin.details(log), [str(self.root / "sessions/s/meta.json")])
        self.assertEqual(devin.details(db), [])

    def test_a_minor_version_gets_its_dot_back(self):
        self.assertEqual(devin.usable("gpt-5-3-codex"), "gpt-5.3-codex")
        self.assertEqual(devin.usable("swe-1-6"), "swe-1.6")
        self.assertEqual(devin.usable("claude-opus-4-5"), "claude-opus-4-5")
        self.assertIsNone(devin.usable("fusion-claude-opus-5-5-medium-sidekick-swe-2-medium"))


class Muse(Case):
    def test_cache_is_inside_input_and_other_usage_events_are_skipped(self):
        def record(ident, kind, **event):
            return {"id": ident, "payload_type": "runtime.session", "recorded_at": 1_780_000_000_000_000,
                    "payload": {"event": {"kind": kind, **event}}}

        usage = {"input_tokens": 1000, "output_tokens": 60, "reasoning_tokens": 50, "cache_read_tokens": 700,
                 "cached_tokens": 700, "cache_write_tokens": 100}
        path = self.write("2026/07/01/s/session.jsonl", [
            record("a", "model_completed", model="muse-spark", usage=usage),
            record("b", "automated_review_completed", model={"model_id": "reviewer"},
                   usage={"input_tokens": 9, "output_tokens": 2, "cached_input_tokens": 4}),
            record("c", "process_stats", usage=usage)])
        parsed = muse.parse(path)
        self.assertEqual(rows(parsed), [("meta", "muse-spark", [200, 60, 700, 100], None),
                                        ("meta", "reviewer", [5, 2, 4, 0], None)])
        self.assertEqual(parsed[0]["rows"][0][2], 1_780_000_000)

    def test_the_provider_is_the_one_picked_for_that_model(self):
        def picked(provider, model):
            return {"payload_type": "runtime.session.metadata",
                    "payload": {"record": {"provider_id": provider, "model_id": model, "workspace_root": "/w"}}}

        def turn(ident, model):
            return {"id": ident, "recorded_at": 1_780_000_000_000_000,
                    "payload": {"event": {"kind": "model_completed", "model": model, "usage": {"input_tokens": 1}}}}

        path = self.write("2026/07/01/s/session.jsonl", [
            picked("aihubmix", "muse-spark-1.2"), turn("a", "muse-spark-1.2"), turn("b", "muse-spark-1.3"),
            picked("muse", "muse-spark-1.2"), turn("c", "muse-spark-1.2")])
        self.assertEqual([r[0] for r in rows(muse.parse(path))], ["aihubmix", "meta", "meta"])

    def test_logs_of_approval_reviews_are_not_read(self):
        """The session's own log has the usage of its reviews."""
        for name in ("session.jsonl", "subagent/c/session.jsonl", "approval-review/r/session.jsonl"):
            self.write(f"2026/07/01/s/{name}", [])
        with mock.patch.dict(os.environ, MUSE_SESSIONS_DIR=str(self.root)):
            found = [os.path.relpath(p, self.root / "2026/07/01/s") for pattern in muse.files() for p in glob.glob(pattern)]
        self.assertEqual(found, ["session.jsonl", "subagent/c/session.jsonl"])


class CommandCode(Case):
    def test_input_includes_both_cache_counts(self):
        reply = {"type": "message", "id": "1", "timestamp": "2026-05-01T10:00:00Z", "model": "anthropic/claude-x",
                 "message": {"role": "assistant", "meta": {"messageId": "m1"}},
                 "usage": {"inputTokens": 1000, "outputTokens": 20, "cacheReadTokens": 600,
                           "cacheWriteTokens": 300, "cacheWriteTokens1h": 100, "costUsd": 0.25}}
        path = self.write("p/s.jsonl", [{"type": "session", "id": "s", "cwd": "/w"}, reply])
        fork = self.write("p/f.jsonl", [{"type": "session", "id": "f"}, reply])
        parsed = commandcode.parse(path)
        self.assertEqual(rows(parsed), [("anthropic", "claude-x", [100, 20, 600, 300], [0, 0.25, 0, 0])])
        self.assertEqual(parsed[0]["rows"][0][8], 100)
        self.assertEqual(keys(parsed), keys(commandcode.parse(fork)))

    def test_checkpoint_sidecars_are_not_transcripts(self):
        self.assertEqual(commandcode.parse(self.write("p/s.checkpoints.jsonl", [])), [])

    def test_a_free_model_costs_nothing_and_an_empty_reply_is_skipped(self):
        reply = lambda ident, **usage: {"type": "message", "id": ident, "timestamp": "2026-05-01T10:00:00Z",
                                        "model": "moonshotai/Kimi-K3", "message": {"role": "assistant"}, "usage": usage}
        path = self.write("p/s.jsonl", [reply("1", inputTokens=5, outputTokens=1, costUsd=0),
                                        reply("2", inputTokens=0, outputTokens=0, costUsd=0)])
        self.assertEqual(rows(commandcode.parse(path)), [("commandcode", "kimi-k3", [5, 1, 0, 0], [0, 0, 0, 0])])


if __name__ == "__main__":
    unittest.main()
