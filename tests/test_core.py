import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import collect
import common
import limits
import prices
import serve
from limits import history
from limits.common import (
    OPENER,
    LimitError,
    RateLimited,
    Reply,
    SignInAgain,
    Source,
    address,
    amount,
    key_source,
    report,
    request,
    retry_after,
    window,
)
from readers import READERS, codex, omp
from status import add_burn

RATES = {"m": {"input": 1, "output": 10, "read": 0.1, "write": 2, "write_1h": 4, "long_over": 1000,
               "long": {"input": 2, "output": 15, "read": 0.2, "write": 4, "write_1h": 8}}}


def lines(folder, name, *entries, cut=""):
    path = Path(folder, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e, separators=(",", ":")) for e in entries) + "\n" + cut)
    return str(path)


class Prices(unittest.TestCase):
    def test_long_prompt_reprices_the_whole_request(self):
        self.assertEqual(prices.cost(RATES["m"], [900, 100, 100, 0]), [0.0009, 0.001, 0.00001, 0])
        self.assertEqual(prices.cost(RATES["m"], [901, 100, 100, 0]), [0.001802, 0.0015, 0.00002, 0])

    def test_hour_writes_cost_more(self):
        self.assertEqual(prices.cost(RATES["m"], [0, 0, 0, 100], 40)[3], (60 * 2 + 40 * 4) / 1e6)

    def test_free_models_and_unknown_models_have_no_price(self):
        self.assertEqual(prices.find(RATES, "x", "seller/m:free"), {})
        self.assertEqual(prices.find(RATES, "x", "other"), {})
        self.assertEqual(prices.find(RATES, "x", "seller/m"), RATES["m"])

    def test_the_maker_sets_the_price_of_a_bare_name(self):
        entry = {"mode": "chat", "output_cost_per_token": 1e-6}
        catalog = {"reseller/z": {**entry, "input_cost_per_token": 9e-6}, "zai/z": {**entry, "input_cost_per_token": 1e-6}}
        self.assertEqual(prices.convert(catalog)["z"]["input"], 1)


class Counting(unittest.TestCase):
    def count(self, *files):
        with (patch.object(omp, "homes", list), patch.object(prices, "load", lambda: RATES),
              patch.object(collect, "claude_logins", lambda now: [[0, "me@example.com"]])):
            sessions = [(cli, path, s) for cli, path in files for s in READERS[cli].parse(path)]
            return sorted(collect.count_requests(sessions)[0])

    def codex(self, folder, name, thread, hour, parent=None, extra=()):
        usage = {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 60}
        return "Codex", lines(
            folder, name, {"type": "session_meta", "payload": {"id": thread, "forked_from_id": parent}},
            {"type": "turn_context", "payload": {"model": "m"}}, *extra,
            {"type": "event_msg", "timestamp": f"2026-01-01T0{hour}:00:00Z",
             "payload": {"type": "token_count", "info": {"total_token_usage": usage, "last_token_usage": usage}}})

    def test_codex_copies_count_once_only_within_one_family(self):
        with tempfile.TemporaryDirectory() as folder:
            first = self.codex(folder, "1", "a", 1)
            fork = self.codex(folder, "2", "b", 2, parent="a")
            stranger = self.codex(folder, "3", "c", 3)
            rows = self.count(first, fork, stranger)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][7], [40, 20, 60, 0])

    def test_codex_priority_costs_twice(self):
        settings = {"type": "event_msg", "payload": {"type": "thread_settings_applied",
                                                     "thread_settings": {"service_tier": "priority"}}}
        with tempfile.TemporaryDirectory() as folder:
            usual, fast = self.count(self.codex(folder, "1", "a", 1)), self.count(self.codex(folder, "2", "b", 1, extra=[settings]))
        self.assertAlmostEqual(sum(fast[0][8]), 2 * sum(usual[0][8]))

    def test_codex_compaction_counts_only_if_nothing_else_logged_it(self):
        def record(id, tokens):
            return {"type": "token_usage_record", "timestamp": "2026-01-01T00:00:00Z",
                    "payload": {"response_id": id, "usage": {"input_tokens": tokens, "output_tokens": 20}}}

        done = [{"type": "compacted", "payload": {"compaction_response_id": id}} for id in ("new", "logged")]
        with tempfile.TemporaryDirectory() as folder:
            rows = self.count(self.codex(folder, "1", "a", 1, extra=[record("new", 500), record("logged", 100), *done]))
        self.assertEqual([r[7] for r in rows], [[500, 20, 0, 0], [40, 20, 60, 0]])

    def test_claude_keeps_the_last_streamed_count_and_adds_advisor_calls(self):
        def reply(output, **more):
            return {"type": "assistant", "requestId": "r", "timestamp": "2026-01-01T00:00:00Z", "message": {
                "id": "x", "model": "m", "usage": {"input_tokens": 10, "output_tokens": output, **more}}}

        advisor = [{"type": "message"}, {"type": "advisor_message", "model": "m", "input_tokens": 300, "output_tokens": 7}]
        with tempfile.TemporaryDirectory() as folder:
            path = lines(folder, "s.jsonl", reply(1), reply(50, iterations=advisor), cut='{"type":"assis')
            rows = self.count(("Claude Code", path), ("Claude Code", path))
        self.assertEqual(sorted(r[7] for r in rows), [[10, 50, 0, 0], [300, 7, 0, 0]])
        self.assertEqual({r[3] for r in rows}, {"me@example.com"})

    def test_claude_replies_without_ids_stay_apart_and_side_question_replays_do_not(self):
        def reply(id, request, second, **usage):
            return {"type": "assistant", "requestId": request, "timestamp": f"2026-01-01T00:00:0{second}Z", "message": {
                "id": id, "model": "m", "usage": {"input_tokens": 10, "output_tokens": 5, **usage}}}

        with tempfile.TemporaryDirectory() as folder:
            path = lines(folder, "s.jsonl", reply("x", "a", 1), reply("x", "b", 2),  # A replay.
                         reply(None, None, 3), reply(None, None, 4), reply("y", None, 5), reply("y", None, 6))
            self.assertEqual(len(self.count(("Claude Code", path))), 5)

    def test_claude_fast_mode_costs_twice_and_hour_writes_never_exceed_the_total(self):
        def reply(**usage):
            return {"type": "assistant", "requestId": "r", "timestamp": "2026-01-01T00:00:00Z", "message": {
                "id": "x", "model": "m", "usage": {"input_tokens": 10, "output_tokens": 5, **usage}}}

        with tempfile.TemporaryDirectory() as folder:
            [usual], [fast], [odd] = (self.count(("Claude Code", lines(folder, f"{i}.jsonl", reply(**u)))) for i, u in enumerate(
                ({}, {"speed": "fast"}, {"cache_creation": {"ephemeral_1h_input_tokens": 500}})))
        self.assertAlmostEqual(sum(fast[8]), 2 * sum(usual[8]))
        self.assertEqual(odd[8], usual[8])

    def test_omp_copies_keep_the_logged_cost(self):
        def reply(cost):
            return {"type": "message", "id": "1", "timestamp": "2026-01-01T00:00:00Z", "message": {
                "role": "assistant", "provider": "p", "model": "m", "usage": {
                    "input": 100, "output": 10, "cacheRead": 0, "cacheWrite": 0, "cost": {"input": cost}}}}

        with tempfile.TemporaryDirectory() as folder:
            free, paid = (("omp", lines(folder, f"sessions/{n}.jsonl", reply(c))) for n, c in (("a", 0), ("b", 0.00001)))
            self.assertEqual(self.count(free, paid)[0][8], [0.00001, 0, 0, 0])
            self.assertEqual(self.count(free)[0][8], [0.0001, 0.0001, 0, 0])


class ClaudeLogins(unittest.TestCase):
    def test_use_goes_to_the_login_of_its_time(self):
        with (tempfile.TemporaryDirectory() as folder, patch.object(collect, "DATA", Path(folder)),
              patch.object(collect, "LOGINS", Path(folder, "logins.json")), patch.object(collect, "folder", lambda *_: Path(folder))):
            self.assertEqual(collect.claude_logins(50), [[50, collect.UNKNOWN]])
            for now, email in ((100, "a"), (200, "a"), (300, "b")):
                Path(folder, ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": email}}))
                logins = collect.claude_logins(now)
            Path(folder, ".claude.json").unlink()
            self.assertEqual(collect.claude_logins(400), logins)
        self.assertEqual([collect.login_at(logins, when) for when in (50, 299, 300)], ["a", "a", "b"])


class Reading(unittest.TestCase):
    def test_one_bad_log_keeps_the_last_good_answer(self):
        good = codex.READERS[0]._replace(parse=lambda path: [{"rows": path}])
        with tempfile.TemporaryDirectory() as folder, patch.object(collect, "CACHE", Path(folder, "cache")):
            log = Path(folder, "log")
            log.write_text("1")
            with patch.dict(READERS, {"X": good._replace(files=lambda: [str(log)])}, clear=True):
                self.assertEqual(collect.parse_all(), ([("X", str(log), {"rows": str(log)})], []))
            log.write_text("22")
            with patch.dict(READERS, {"X": good._replace(files=lambda: [str(log)], parse=lambda path: 1 / 0)}, clear=True):
                sessions, problems = collect.parse_all()
            self.assertEqual((len(sessions), problems[0][0]), (1, "X"))
            with patch.dict(READERS, {"Y": good._replace(files=lambda: 1 / 0)}, clear=True):
                self.assertIn("Y", [cli for cli, _, _ in collect.parse_all()[1]])
            log.unlink()
            with patch.dict(READERS, {"X": good._replace(files=lambda: [str(log)])}, clear=True):
                self.assertEqual(len(collect.parse_all()[0]), 1)


class LimitHistory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.path = Path(folder.name), Path(folder.name, "limits.db")
        omp_homes = patch("limits.history.homes", lambda: [self.home])
        omp_homes.start()
        self.addCleanup(omp_homes.stop)

    def record(self, at, left, resets_at, plan="Max"):
        history.record(self.path, [report("Claude", [window("Week", left, resets_at), window("Balance", money="$5 left")],
                                          "a@example.com", plan, fetched_at=at)])

    def test_only_changes_are_kept(self):
        for at, left, resets_at in ((1000, 0.8, 90000), (1300, 0.8, 90000), (1600, 0.8, 90001), (1900, 0.7, 90000),
                                    (1900, 0.7, 90000), (95000, 0.7, 180000), (96000, 1, 200000), (97000, 1, 201000)):
            self.record(at, left, resets_at)
        self.record(1000, 0.5, 90000, "Team")
        week, team = history.load(self.path)
        self.assertEqual([p[:2] for p in week["points"]], [(1000, 0.8), (1900, 0.7), (95000, 0.7), (96000, 1)])
        self.assertEqual((week["account"], week["plan"], week["window"], team["plan"]), ("a@example.com", "Max", "Week", "Team"))

    def test_the_record_omp_kept_is_copied_once_under_our_names(self):
        with closing(sqlite3.connect(self.home / "agent.db")) as db, db:
            db.execute("create table usage_history (provider, account_key, email, label, window_label, recorded_at, used_fraction, resets_at)")
            db.executemany("insert into usage_history values (?, ?, ?, ?, ?, ?, ?, ?)", [
                ("anthropic", "k1", "a@example.com", "Claude 7 Day", "7 Day", 1000000, 0.25, 9000000),
                ("anthropic", "k1", "a@example.com", "Claude 7 Day (Fable)", "7 Day", 1000000, 1.2, None),
                ("openai-codex", "k2", "a@example.com", "5 hours", "5 hours", 1000000, 0.5, None),
                ("x-litellm", "k3", None, "Key budget", "30d", 1000000, 0.5, None),
                ("x-litellm", "k3", None, "Credit balance", "balance", 1000000, None, None),
                ("commandcode", "k4", "a@example.com", "Weekly limit", "Weekly", 1000000, 0.5, None),
                ("commandcode", "k5", "a@example.com", "Weekly limit", "Weekly", 1100000, 0.1, None)])
        self.record(2000, 0.5, 9000)
        self.assertEqual([(r["provider"], r["account"], r["plan"], r["window"], r["points"]) for r in history.load(self.path)], [
            ("Claude", "a@example.com", "", "Week", [(1000, 0.75, 9000)]),
            ("Claude", "a@example.com", "", "Week, Fable", [(1000, 0, None)]),
            ("Claude", "a@example.com", "Max", "Week", [(2000, 0.5, 9000)]),
            ("Codex", "a@example.com", "", "5 hours", [(1000, 0.5, None)]),
            ("LiteLLM", "", "", "Key budget", [(1000, 0.5, None)])])

    def test_an_omp_record_in_another_form_is_left_alone(self):
        with closing(sqlite3.connect(self.home / "agent.db")) as db, db:
            db.execute("create table usage_history (provider, share)")
        self.assertEqual(history.load(self.path), [])


class PlanPrices(unittest.TestCase):
    def test_a_price_is_saved_only_if_it_is_one_and_only_for_this_computer(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def send(body, **headers):
            asked = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/price", body.encode(), headers)
            try:
                with urllib.request.urlopen(asked) as answer:
                    return json.load(answer)
            except urllib.error.HTTPError as error:
                with error:
                    return error.code

        with tempfile.TemporaryDirectory() as folder, patch.object(common, "CONFIG", Path(folder, "config.json")):
            common.save_config({"limits": ["claude"]})
            self.assertEqual(send('{"account": "Claude: a", "price": 200}'), {"Claude: a": 200})
            self.assertEqual(send('{"account": "Codex: a", "price": 19.5}'), {"Claude: a": 200, "Codex: a": 19.5})
            for bad in ("", "[]", "{}", '{"account": 1, "price": 1}', '{"account": "a", "price": "1"}', '{"account": "a", "price": -1}',
                        '{"account": "a", "price": NaN}', '{"account": "a", "price": true}'):
                self.assertEqual(send(bad), 400, bad)
            self.assertEqual(send('{"account": "a", "price": 1}', Origin="https://example.com"), 403)
            self.assertEqual(send('{"account": "Codex: a", "price": 0}'), {"Claude: a": 200})
            self.assertEqual(common.config(), {"limits": ["claude"], "prices": {"Claude: a": 200}})


class Limits(unittest.TestCase):
    def setUp(self):
        omp_homes = patch("limits.history.homes", list)
        omp_homes.start()
        self.addCleanup(omp_homes.stop)

    def source(self, answer):
        def fetch():
            if isinstance(answer, Exception):
                raise answer
            return answer
        return Source("x", "X", "", lambda: True, fetch)

    def test_a_fresh_answer_is_not_asked_again(self):
        first = limits.check(self.source([1]), {}, 0)
        self.assertEqual(limits.check(self.source([2]), first, limits.FRESH - 1)["reports"], [1])
        self.assertEqual(limits.check(self.source([2]), first, limits.FRESH)["reports"], [2])

    def test_a_failure_keeps_the_last_answer_and_waits_longer_each_time(self):
        answer = limits.check(self.source([1]), {}, 0)
        waits = []
        for _ in range(6):
            now = answer["next"]
            answer = limits.check(self.source(LimitError("down")), answer, now)
            waits.append(answer["next"] - now)
        self.assertEqual((answer["reports"], answer["error"]), ([1], "down"))
        self.assertEqual(waits, [300, 600, 1200, 2400, 3600, 3600])

    def test_a_pause_the_provider_asks_for_is_kept_in_full(self):
        self.assertEqual(limits.check(self.source(RateLimited(9000)), {}, 0)["next"], 9000)
        self.assertEqual(limits.check(self.source(RateLimited()), {}, 0)["next"], limits.FRESH)

    def test_a_limit_is_full_again_after_its_reset(self):
        self.assertEqual(limits.renewed(window("Week", 0.2, 100, 50), 101), window("Week", 1, None, 50))
        for kept in (window("Week", 0.2, 100, 50), window("Budget", 0, 90, None, "$5 of $5"), window("Balance", None, 90)):
            self.assertEqual(limits.renewed(kept, 100 - 1 if kept["name"] == "Week" else 101), kept)

    def test_one_account_is_not_given_the_cost_of_another_login(self):
        only = report("Codex", [], "a@example.com", logs="openai-codex")
        used = {"a@example.com": [1, 10], "b@example.com": [2, 20], "unknown account": [4, 40]}
        providers = add_burn([only], {"openai-codex": used, "codex": {"API key": [8, 80]}, "bifrost": {"API key": [16, 5]}})
        self.assertEqual((only["todayCost"], only["todayTokens"]), (5, 50))
        self.assertEqual(providers, [{"name": "Bifrost", "cost": 16, "tokens": 5}, {"name": "Codex", "cost": 15, "tokens": 150}])

    def test_an_unknown_error_never_shows_its_text(self):
        self.assertNotIn("secret", limits.check(self.source(KeyError("secret")), {}, 0)["error"])

    def test_the_same_account_shows_once_but_two_plans_on_one_email_show_twice(self):
        def one(plan):
            return report("Claude", [window("Week", 0.5)], "a@example.com", plan, fetched_at=1)

        with (tempfile.TemporaryDirectory() as folder, patch.object(limits, "DATA", Path(folder)),
              patch.object(limits, "CACHE", Path(folder, "limits.json")),
              patch.object(limits, "enabled", lambda: [self.source([one("Pro")]), self.source([one("Team"), one("Max")])._replace(id="omp")])):
            reports, _ = limits.read(now=0)
        self.assertEqual([r["plan"] for r in reports], ["Team", "Max"])

    def test_an_old_answer_is_marked_and_says_why(self):
        def one(account, at):
            return report("Claude", [window("Week", 0.5)], account, fetched_at=at, problem="Refused")

        with (tempfile.TemporaryDirectory() as folder, patch.object(limits, "DATA", Path(folder)),
              patch.object(limits, "CACHE", Path(folder, "limits.json")),
              patch.object(limits, "enabled", lambda: [self.source([one("new", 9000), one("old", 1000)])])):
            reports, _ = limits.read(now=9100)
        self.assertEqual([(r["account"], r["stale"], r["problem"]) for r in reports], [("new", False, ""), ("old", True, "Refused")])

    def test_reading_a_database_leaves_no_files_behind(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.db")
            with closing(sqlite3.connect(path)) as writer:
                writer.executescript("pragma journal_mode = wal; create table t (x); insert into t values (1)")
                with closing(common.database(path)) as db:  # What the tool has not merged yet counts too.
                    self.assertEqual(db.execute("select x from t").fetchone()["x"], 1)
            with closing(common.database(path)) as db:
                self.assertEqual((common.columns(db, "t"), common.columns(db, "none")), ({"x"}, set()))
            self.assertEqual(os.listdir(folder), ["a.db"])

    def test_a_worktree_counts_as_its_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            (home / "app/.git/worktrees/fix").mkdir(parents=True)
            for tree, pointer in (("fix", f"{home}/app/.git/worktrees/fix"), ("near", "../app/.git/worktrees/fix"),
                                  ("bare", f"{home}/app/worktrees/fix"), ("app/lib", "../.git/modules/lib")):
                (home / tree).mkdir(parents=True)
                (home / tree / ".git").write_text(f"gitdir: {pointer}\n")
            names = [collect.repo_name(str(home / p)) for p in ("app/src/gone", "fix/src", "near", "bare", "app/lib")]
        self.assertEqual(names, ["app", "app", "app", "app", "lib"])

    def test_a_new_key_is_tried_at_once_and_only_open_values_are_listed(self):
        source = key_source("x", "X", "X_API_KEY", "", list, optional={"X_REGION": ("Region", {"": "A", "b": "B"})})
        with (tempfile.TemporaryDirectory() as folder, patch.object(limits, "DATA", Path(folder)),
              patch.object(limits, "CACHE", Path(folder, "limits.json")), patch.object(common, "CONFIG", Path(folder, "config")),
              patch.object(limits, "SOURCES", {"x": source})):
            common.save_config({"settings": {"X_API_KEY": "secret", "X_REGION": "b"}})
            limits.save_cache({"x": {"next": 9e9}, "y": {"next": 9e9}})
            limits.turn("x", True)
            self.assertEqual(list(limits.load_cache()), ["y"])
            listed, = limits.listing()
        self.assertEqual([f["value"] for f in listed["settings"]], [None, "b"])
        self.assertTrue(listed["found"] and listed["on"])

    def test_saved_resets_come_soonest_first(self):
        found = report("Codex", [], resets=[None, "2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z"])["resets"]
        self.assertEqual([r["expiresAt"] for r in found], [1767225600, 1767312000, None])

    def test_amounts(self):
        def money(**more):
            return amount("", **more)["money"], amount("", **more)["left"]

        self.assertEqual(money(used=2.5, limit=10, unit="$"), ("$2.50 of $10.00", 0.75))
        self.assertEqual(money(left=7.5, limit=10, unit="credits"), ("2.50 of 10 credits", 0.75))
        self.assertEqual(money(left=12345678901), ("12,345,678,901 left", None))
        self.assertEqual(money(used=3, limit=0, unit="credits"), ("3 credits used", None))

    def test_logins_go_only_to_https_or_this_computer(self):
        for url in ("http://example.com", "http://localhost.example.com", "file:///etc/passwd", "ftp://localhost"):
            with self.assertRaises(LimitError):
                request(url)
            with patch("limits.common.setting", lambda name, url=url: url), self.assertRaises(LimitError):
                address("X_URL")

    def test_a_login_page_means_signed_out(self):
        with patch.object(OPENER, "open", lambda *_, **__: Reply(b"<!doctype html>")), self.assertRaises(SignInAgain):
            request("https://example.com")

    def test_an_endless_answer_is_refused(self):
        with (patch("limits.common.LARGEST", 10), self.assertRaises(LimitError),
              patch.object(OPENER, "open", lambda *_, **__: Reply(b"1" * 11))):
            request("https://example.com")

    def test_what_is_saved_is_private(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "new/usage.json")
            common.save(path, "{}")
            self.assertEqual([p.stat().st_mode & 0o777 for p in (path, path.parent)], [0o600, 0o700])
            self.assertEqual(os.listdir(path.parent), ["usage.json"])

    def test_retry_after_can_be_seconds_or_a_date(self):
        self.assertEqual(retry_after("120"), 120)
        self.assertEqual(retry_after("Thu, 01 Jan 1970 00:00:00 GMT"), 0)
        self.assertEqual(retry_after("9" * 400), 86400)


class OmpLimits(unittest.TestCase):
    def test_only_usable_resets_and_limits_the_plan_has_show(self):
        from limits.omp import reports
        credit = {"status": "available", "expiresAt": "2026-01-01T00:00:00Z"}
        [found] = reports([{"provider": "anthropic", "fetchedAt": 1000, "limits": [
            {"label": "Weekly", "scope": {"tier": "opus"}, "window": {"id": "7d", "durationMs": 604800000, "resetsAt": 2e12},
             "amount": {"unit": "percent", "limit": 100, "usedFraction": 0.25}},
            {"label": "Credits", "scope": {}, "amount": {"unit": "usd", "limit": 0}}],
            "metadata": {"email": "a@example.com", "inactiveSharedGates": ["5h"]},
            "resetCredits": {"credits": [credit, {**credit, "usable": False}, {**credit, "status": "redeemed"}]}}])
        self.assertEqual([(w["name"], w["left"], w["duration"]) for w in found["windows"]],
                         [("Week, Opus", 0.75, 604800)])
        self.assertEqual(len(found["resets"]), 1)

    def test_a_login_the_organisation_refuses_says_so(self):
        from limits.omp import reports
        one = {"provider": "anthropic", "fetchedAt": 1000, "limits": []}
        found = reports([{**one, "metadata": {"email": "a@example.com"}}, {**one, "metadata": {"email": "b@example.com"}}],
                        [{"provider": "anthropic", "email": "a@example.com", "blockedUntilMs": 1767268800000}])  # 1 Jan, 12:00 UTC
        self.assertEqual(["paused this login until 1 Jan." in r["problem"] for r in found], [True, False])


if __name__ == "__main__":
    unittest.main()
