import contextlib
import glob
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from readers import claude_forks, codewhale, codex_forks, fx, omp, openclaw, pi, piebald, proma, zerostack

TS = "2026-10-12T01:00:00.000Z"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, *records):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records))
        return str(path)

    @contextlib.contextmanager
    def home(self, **settings):
        """The test folder as home, with these environment variables and no others."""
        env = {"HOME": str(self.dir), "USERPROFILE": str(self.dir), **settings}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(common, "config", dict), \
                mock.patch.object(pi, "HOME", self.dir), mock.patch.object(omp, "HOME", self.dir):
            yield

    def found(self, readers, name):
        [reader] = [r for r in readers if r.name == name]
        return {Path(p).name for pattern in reader.files() for p in glob.glob(pattern, recursive=True)}


def tokens(sessions):
    return [r[6] for s in sessions for r in s["rows"]]


def reply(id, usage, **message):
    return {"type": "message", "id": id, "timestamp": TS,
            "message": {"role": "assistant", "model": "m1", "provider": "openai", "usage": usage, **message}}


def usage(i, o, r=0, w=0, **more):
    return {"input": i, "output": o, "cacheRead": r, "cacheWrite": w, **more}


class Pi(Base):
    def test_replies_summaries_and_standalone_usage(self):
        path = self.write(
            "a.jsonl", {"type": "session", "id": "s", "cwd": "/w"},
            reply("a1", usage(100, 50, 10, 5, reasoning=20, cacheWrite1h=2, cost={"total": 0.5}), responseId="resp1"),
            {"type": "compaction", "id": "c1", "timestamp": TS, "usage": usage(184, 36)},
            {"type": "usage", "id": "u1", "timestamp": TS, "kind": "cache_warm", "usage": usage(0, 0, 0, 512)},
            {"type": "usage", "id": "u2", "timestamp": TS, "kind": "subagent", "usage": usage(9, 9)},
            reply("a2", usage(0, 0)))
        [s] = pi.parse(path)
        self.assertEqual(tokens([s]), [[100, 50, 10, 5], [184, 36, 0, 0], [0, 0, 0, 512]])
        first, summary, warm = s["rows"]
        self.assertEqual((first[0], first[7], first[8]), ("resp1", [0, 0.5, 0, 0], 2))
        self.assertEqual(summary[3:5], ("unknown", "tools/summaries"))
        self.assertIsNone(warm[7])
        self.assertEqual(s["cwd"], "/w")

    def test_tau_takes_cwd_and_provider_from_its_own_records(self):
        path = self.write("t.jsonl", {"type": "session_info", "cwd": "/w", "timestamp": 1788585460.7},
                          {"type": "model_change", "model": "gpt-x", "provider": "openai"},
                          {"type": "message", "id": "x", "timestamp": 1788585469.0, "message": {
                              "role": "assistant", "provider": "unknown", "model": "gpt-x", "usage": usage(3, 4)}})
        [s] = pi.parse(path)
        self.assertEqual((s["cwd"], s["rows"][0][3], s["rows"][0][2], tokens([s])),
                         ("/w", "openai", 1788585469.0, [[3, 4, 0, 0]]))

    def test_gjc_entries_without_their_own_time_stay_apart(self):
        def record(ms):
            return {"type": "message", "id": "msg_001", "message": {
                "role": "assistant", "model": "m", "provider": "p", "timestamp": ms, "usage": usage(10, 5)}}
        [s] = pi.parse(self.write("g.jsonl", record(1700000001000), record(1700000002000)))
        self.assertEqual([r[2] for r in s["rows"]], [1700000001, 1700000002])
        self.assertNotEqual(s["rows"][0][0], s["rows"][1][0])

    def test_prime_uses_the_last_aggregate_of_reply_and_subagents(self):
        def attributed(*aggregate):
            return {"type": "child_usage_attributed", "targetId": "a1", "childUsage": usage(1, 1),
                    "aggregateUsage": usage(*aggregate)}
        path = self.write("p.jsonl", reply("a1", usage(10, 1)), attributed(20, 3, 4, 1), attributed(30, 7, 5, 2))
        self.assertEqual(tokens(pi.parse(path)), [[30, 7, 5, 2]])

    def test_senpi_reads_both_folders_and_its_task_agents(self):
        self.write(".senpi/agent/sessions/w/a.jsonl", {"type": "session", "cwd": str(self.dir / "project")})
        for name in (".omo/agent/sessions/w/b.jsonl", "project/.omo/senpi-task/children/c.jsonl",
                     ".prime/agent/sessions/w/d.jsonl", ".prime/agent/session-artifacts/e.jsonl"):
            self.write(name)
        with self.home():
            self.assertEqual(self.found(pi.READERS, "Senpi"), {"a.jsonl", "b.jsonl", "c.jsonl"})
            self.assertEqual(self.found(pi.READERS, "Prime Agent"), {"d.jsonl"})

    def test_moved_sessions_count_beside_the_older_ones(self):
        for name in (".pi/agent/sessions/w/old.jsonl", "moved/w/new.jsonl"):
            self.write(name)
        self.write(".pi/agent/settings.json", {"sessionDir": "~/moved"})
        with self.home():
            self.assertEqual(self.found(pi.READERS, "Pi"), {"old.jsonl", "new.jsonl"})

    def test_leaves_omp_sessions_to_the_omp_reader(self):
        self.write(".omp/agent/sessions/w/a.jsonl")
        with self.home(PI_CODING_AGENT_DIR=str(self.dir / ".omp/agent")):
            self.assertEqual(self.found(pi.READERS, "Pi"), set())

    def test_a_logged_zero_is_an_unknown_price(self):
        [s] = pi.parse(self.write("k.jsonl", reply("a", usage(1, 2, cost={"input": 0, "total": 0}))))
        self.assertIsNone(s["rows"][0][7])

    def test_subagent_artifacts_are_not_sessions(self):
        self.assertEqual(pi.parse(self.write("subagent-artifacts/x.jsonl", reply("a1", usage(1, 1)))), [])


class OpenClaw(Base):
    records = [{"type": "session", "id": "s1", "cwd": "/w"},
               {"type": "model_change", "modelId": "m2", "provider": "anthropic"},
               {"type": "message", "id": "e1", "timestamp": TS,
                "message": {"role": "assistant", "usage": usage(10, 20, 30, 40)}},
               reply("e2", usage(10, 20), api="openclaw-transcript"),
               reply("e3", usage(10, 20), provider="openclaw", model="delivery-mirror")]

    def test_jsonl_skips_delivery_copies(self):
        [s] = openclaw.parse(self.write("main/sessions/s1.jsonl", *self.records))
        self.assertEqual(tokens([s]), [[10, 20, 30, 40]])
        self.assertEqual(s["rows"][0][3:5], ("anthropic", "m2"))

    def test_database_and_jsonl_copies_share_keys(self):
        path = self.dir / "openclaw-agent.sqlite"
        db = sqlite3.connect(path)
        db.execute("create table transcript_events(session_id, seq, event_json, created_at)")
        db.executemany("insert into transcript_events values ('s1', ?, ?, 1)",
                       [(n, json.dumps(r)) for n, r in enumerate(self.records)])
        db.execute("create table session_transcript_archives(session_id, generation, encoding, archive_blob, created_at)")
        db.execute("insert into session_transcript_archives values ('s0', 0, 'identity', ?, 1)",
                   (json.dumps(reply("old", usage(1, 2))).encode(),))
        db.commit()
        db.close()
        live, archived = openclaw.parse(str(path))
        self.assertEqual((live["id"], tokens([live])), ("s1", [[10, 20, 30, 40]]))
        self.assertEqual((archived["id"], tokens([archived])), ("s0", [[1, 2, 0, 0]]))
        [copy] = openclaw.parse(self.write("s1.jsonl", *self.records))
        self.assertEqual(copy["rows"][0][0], live["rows"][0][0])
        untimed = reply("old", usage(1, 2))
        del untimed["timestamp"]
        [first] = openclaw.parse(self.write("a.jsonl", untimed))
        os.utime(self.write("b.jsonl", untimed), (5, 5))
        [second] = openclaw.parse(str(self.dir / "b.jsonl"))
        self.assertEqual(first["rows"][0][0], second["rows"][0][0])

    def test_a_codex_turn_counts_from_its_rollout_or_else_from_the_copy(self):
        thread = "0199a213-81c0-7800-8aa1-bbab2a035a53"
        log = self.write("agents/main/sessions/s1.jsonl", reply(
            "e1", usage(600, 160, 3500), idempotencyKey=f"codex-app-server:{thread}:turn:assistant"))
        with mock.patch.object(openclaw.codex, "files", list):
            self.assertEqual(tokens(openclaw.parse(log)), [[600, 160, 3500, 0]])
            counts = {"input_tokens": 4100, "cached_input_tokens": 3500, "output_tokens": 160, "total_tokens": 4260}
            rollout = self.write(
                f"agents/main/agent/codex-home/sessions/2026/10/12/rollout-2026-10-12T01-00-00-{thread}.jsonl",
                {"type": "session_meta", "payload": {"id": thread}}, {"type": "turn_context", "payload": {"model": "gpt-x"}},
                {"type": "event_msg", "timestamp": TS, "payload": {"type": "token_count", "info": {
                    "last_token_usage": counts, "total_token_usage": counts}}})
            self.assertEqual(tokens(openclaw.parse(log)), [])
        self.assertEqual(tokens(openclaw.parse(rollout)), [[600, 160, 3500, 0]])

    def test_finds_deleted_sessions_and_databases(self):
        for name in ("sessions/a.jsonl.deleted.2026", "sessions/sessions.json", "agent/openclaw-agent.sqlite"):
            self.write(f".openclaw/agents/main/{name}")
        with mock.patch.object(openclaw, "HOME", self.dir):
            found = {Path(p).name for pattern in openclaw.READERS[0].files() for p in glob.glob(pattern, recursive=True)}
        self.assertEqual(found, {"a.jsonl.deleted.2026", "openclaw-agent.sqlite"})


class ClaudeForks(Base):
    def record(self, model, id="msg_1", **usage):
        return {"type": "assistant", "sessionId": "s", "cwd": "/sandbox", "timestamp": TS,
                "message": {"id": id, "model": model, "usage": {
                    "input_tokens": 7, "output_tokens": 8, "cache_read_input_tokens": 9,
                    "cache_creation_input_tokens": 10, **usage}}}

    def test_openclaude_provider_and_missing_ids(self):
        advisor = [{"type": "advisor_message", "model": "claude-x", "input_tokens": 1, "output_tokens": 2}]
        path = self.write("o.jsonl", self.record("deepseek-chat", None, iterations=advisor),
                          self.record("deepseek-chat", None))
        [s] = claude_forks.parse(path)
        self.assertEqual(tokens([s]), [[7, 8, 9, 10], [1, 2, 0, 0], [7, 8, 9, 10]])
        self.assertEqual([r[3] for r in s["rows"]], ["deepseek", "anthropic", "deepseek"])
        self.assertEqual(len({r[0] for r in s["rows"]}), 3)

    def test_cowork_finds_both_depths_and_reads_title_and_folder(self):
        root = "Claude/local-agent-mode-sessions/org/ws"
        for base in (f"{root}/local_a", f"{root}/agent/local_ditto_b"):
            self.write(f"{base}.json", {"title": "Plan", "userSelectedFolders": ["/real"]})
            self.write(f"{base}/.claude/projects/-s/u.jsonl", self.record("claude-x"))
        self.write(f"{root}/local_a/audit.jsonl", self.record("claude-x"))
        with mock.patch.object(claude_forks, "app_support", lambda name: self.dir / name):
            found = [p for pattern in claude_forks.cowork_files() for p in glob.glob(pattern, recursive=True)]
        self.assertEqual(len(found), 2)
        [s] = claude_forks.parse_cowork(found[0])
        self.assertEqual((s["title"], s["cwd"], tokens([s])), ("Plan", "/real", [[7, 8, 9, 10]]))

    def test_cowork_with_a_third_party_model_names_the_folder_by_part_of_the_id(self):
        path = self.write("ws/1a2b/.claude/projects/-s/u.jsonl", self.record("claude-x"))
        about = self.write("ws/local_1a2b-3c4d.json", {"title": "Plan", "emailAddress": "a@b.c"})
        [s] = claude_forks.parse_cowork(path)
        self.assertEqual((s["title"], s["account"], s["cwd"]), ("Plan", "a@b.c", None))
        self.assertEqual(claude_forks.descriptions(path), [Path(about)])


class CodexForks(Base):
    def rollout(self, thread, parent=None):
        last = {"input_tokens": 4100, "cached_input_tokens": 3500, "output_tokens": 160,
                "reasoning_output_tokens": 48, "total_tokens": 4260}
        return self.write(f"sessions/rollout-{thread}.jsonl",
                          {"type": "session_meta",
                           "payload": {"id": thread, "model_provider": "augure", "forked_from_id": parent}},
                          {"type": "turn_context", "payload": {"model": "ossington-5"}},
                          {"type": "event_msg", "timestamp": TS, "payload": {
                              "type": "token_count", "info": {"last_token_usage": last, "total_token_usage": last}}})

    def test_provider_and_the_thread_a_fork_copies(self):
        [first] = codex_forks.parse(self.rollout("aaa"))
        [fork] = codex_forks.parse(self.rollout("bbb", "aaa"))
        self.assertEqual(tokens([first]), [[600, 160, 3500, 0]])
        self.assertEqual(first["rows"][0][3:5], ("augure", "ossington-5"))
        self.assertEqual((first["thread"], first["parent"], fork["thread"], fork["parent"]), ("aaa", None, "bbb", "aaa"))
        self.assertEqual(fork["rows"][0][0], first["rows"][0][0])


class CodeWhale(Base):
    def test_total_and_logged_cost_and_the_migrated_copy(self):
        def parse(folder, cost):
            [s] = codewhale.parse(self.write(f"{folder}/sessions/x.json", {"metadata": {
                "id": "x", "total_tokens": 900, "model": "m", "updated_at": TS, "cost": cost}, "messages": []}))
            [found] = s["rows"]
            return found

        paid = parse(".deepseek", {"session_cost_usd": 0.25, "subagent_cost_usd": 0.05})
        self.assertEqual(paid[6], [900, 0, 0, 0])
        self.assertAlmostEqual(paid[7][1], 0.3)
        self.assertEqual(parse(".codewhale", {"session_cost_usd": 0})[7], [0, 0, 0, 0])
        self.assertIsNone(parse(".codewhale", None)[7])
        self.assertEqual(parse(".codewhale", None)[0], paid[0])


class Zerostack(Base):
    def test_one_row_of_session_totals(self):
        path = self.write("z.json", {"id": "z", "total_input_tokens": 34119, "total_output_tokens": 22,
                                     "updated_at": TS, "model": "a/b", "provider": "openrouter"})
        [s] = zerostack.parse(path)
        self.assertEqual((tokens([s]), s["rows"][0][0], s["rows"][0][3]), ([[34119, 22, 0, 0]], "z", "openrouter"))


class Fx(Base):
    totals = {"input_tokens": 100, "output_tokens": 20, "cache_read_tokens": 30, "cache_write_tokens": 10,
              "reasoning_tokens": 5}

    def frame(self, seq, **more):
        return {"v": 1, "seq": seq, "ts": 1000, **more}

    def test_snapshot_input_includes_cache_and_partial_billing_is_not_a_cost(self):
        for billing, cost in (("complete", [0, 0.2, 0, 0]), ("partial", None)):
            path = self.write("s/usage-v2.json", {"session_id": "s", "snapshot": {
                "billing": billing, "models": [{"model": "zai/glm", "total_cost": 0.2, **self.totals}]}})
            [s] = fx.parse(path)
            self.assertEqual(tokens([s]), [[60, 20, 30, 10]])
            self.assertEqual((s["rows"][0][3:5], s["rows"][0][7]), (("zai", "glm"), cost))

    def test_snapshot_names_a_subscription_as_its_provider(self):
        path = self.write("s/usage-v2.json", {"snapshot": {"models": [{"model": "codex/gpt-x", **self.totals}]}})
        [s] = fx.parse(path)
        self.assertEqual(s["rows"][0][3:5], ("openai-codex", "gpt-x"))

    def test_a_growth_that_got_no_model_call_stays_apart(self):
        path = self.write("v2/s/log.jsonl",
                          self.frame(1, kind="set", key="usage", value={"input_tokens": 7, "output_tokens": 1}),
                          self.frame(2, kind="set", key="usage", value={"input_tokens": 27, "output_tokens": 4}),
                          self.frame(3, kind="item", type="model_call", data={
                              "provider": "grok", "model": "grok-x", "input_tokens": 20, "output_tokens": 3}))
        [s] = fx.parse(path)
        self.assertEqual([(r[4], r[6]) for r in s["rows"]], [("fx-unknown", [7, 1, 0, 0]), ("grok-x", [20, 3, 0, 0])])

    def test_log_counts_each_growth_once(self):
        grown = {k: v * 2 for k, v in self.totals.items()}
        path = self.write("v2/s/log.jsonl",
                          self.frame(1, kind="set", key="usage", value=self.totals),
                          self.frame(2, kind="item", type="model_call", data={
                              "provider": "codex", "model": "gpt-x", "input_tokens": 100, "output_tokens": 20}),
                          self.frame(3, kind="snapshot", state={"usage": self.totals}),
                          self.frame(4, kind="set", key="usage", value=grown))
        [s] = fx.parse(path)
        self.assertEqual(tokens([s]), [[60, 20, 30, 10]] * 2)
        self.assertEqual([r[3:5] for r in s["rows"]], [("openai-codex", "gpt-x"), ("unknown", "fx-unknown")])

    def test_fork_does_not_count_the_copied_frames(self):
        grown = {k: v * 2 for k, v in self.totals.items()}
        path = self.write("v2/f/log.jsonl",
                          self.frame(1, kind="session_created", forked_from={"seq": 2}),
                          self.frame(2, kind="set", key="usage", value=self.totals),
                          self.frame(3, kind="set", key="usage", value=grown))
        self.assertEqual(tokens(fx.parse(path)), [[60, 20, 30, 10]])


class Piebald(Base):
    def test_reasoning_is_added_to_output_and_times_are_utc(self):
        path = self.dir / "app.db"
        db = sqlite3.connect(path)
        db.executescript("""
            create table projects(id integer primary key, directory, name);
            create table chats(id integer primary key, title, project_id);
            create table messages(id integer primary key, parent_chat_id, role, model, created_at, input_tokens,
                                  output_tokens, reasoning_tokens, cache_read_tokens, cache_write_tokens);
            insert into projects values (1, '/w', 'w');
            insert into chats values (1, 'Chat', 1);
            insert into messages values (1, 1, 'user', null, '2026-05-01T10:00:01Z', 9, null, null, null, null);
            insert into messages values (2, 1, 'assistant', 'claude-x', '2026-05-01 10:00:02', 10, 20, 7, 5, null);
        """)
        db.commit()
        db.close()
        [s] = piebald.parse(str(path))
        self.assertEqual((tokens([s]), s["cwd"], s["rows"][0][2]), ([[10, 27, 5, 0]], "/w", 1777629602.0))


class Proma(Base):
    def test_display_copy_of_a_pi_reply_is_dropped(self):
        native = self.write("sdk-config/sessions/pi.jsonl", {"type": "session", "id": "p"},
                            reply("a", usage(1, 2, cost={"total": 0})))
        self.write("agent-sessions.json", {"sessions": [  # Written on another machine.
            {"id": "d", "piSessionFile": "/elsewhere/pi.jsonl", "piEntryBindings": {"copy": "a", "lost": "gone"}}]})
        counts = {"input_tokens": 5, "output_tokens": 6, "cache_read_input_tokens": 7}
        display = self.write("agent-sessions/d.jsonl",
                             {"type": "assistant", "uuid": "copy", "_createdAt": 1778000000123, "message": {"usage": counts}},
                             {"type": "assistant", "uuid": "lost", "_createdAt": 1778000000123, "message": {"usage": counts}},
                             {"type": "assistant", "_createdAt": 1778000000123, "message": {"id": "msg", "usage": counts}})
        [s] = proma.parse(display)
        self.assertEqual(([r[0] for r in s["rows"]], tokens([s]), s["rows"][0][2]),
                         (["lost", "msg"], [[5, 6, 7, 0]] * 2, 1778000000.123))
        [pi_log] = proma.parse(native)
        self.assertEqual((tokens([pi_log]), pi_log["rows"][0][7]), ([[1, 2, 0, 0]], [0, 0, 0, 0]))  # Proma only logs known costs.
        self.assertEqual(proma.beside(display), [self.dir / "agent-sessions.json", Path(native)])


class Folders(Base):
    def test_no_log_belongs_to_two_readers(self):
        """Put a file wherever any reader looks, then see that one reader finds it."""
        code = """if True:
            import glob, re
            from pathlib import Path
            from readers import READERS
            patterns = [(r.name, pattern) for r in READERS.values() for pattern in r.files()]
            for _, pattern in patterns:
                sample = Path(re.sub(r"[*]+", "any", re.sub(r"\\[0-9.*?\\]|[?]", "0", pattern)))
                sample.parent.mkdir(parents=True, exist_ok=True)
                sample.touch()
            owners = {}
            for name, pattern in patterns:
                for path in glob.glob(pattern, recursive=True):
                    owners.setdefault(path, set()).add(name)
            print(len(owners))
            for path, names in owners.items():
                if len(names) > 1:
                    print(sorted(names), path)
        """
        env = {"HOME": str(self.dir), "USERPROFILE": str(self.dir), "PATH": os.environ["PATH"]}
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60,
                              cwd=Path(__file__).parents[1])
        self.assertEqual(done.stderr, "")
        count, *shared = done.stdout.splitlines()
        self.assertGreater(int(count), 100)
        self.assertEqual(shared, [])


if __name__ == "__main__":
    unittest.main()
