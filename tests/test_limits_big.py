"""Claude, Codex, Copilot, Google, Cursor and Grok Bot limit checks, on made-up replies shaped like the upstream fixtures."""
import base64
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import common
from limits import antigravity, claude, codex, copilot, cursor, gemini, google_developer, grokbot, vertex, vscode
from limits.common import LimitError, RateLimited, SignInAgain


def jwt(payload):
    return "x." + base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=") + ".x"


def lefts(report):
    return {w["name"]: None if w["left"] is None else round(w["left"], 4) for w in report["windows"]}


def one(report, name):
    return next(w for w in report["windows"] if w["name"] == name)


def at(text):
    return datetime.fromisoformat(text).timestamp()


class Isolated(unittest.TestCase):
    """No real home, settings or shell variables."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for patcher in (patch.object(common, "CONFIG", self.home / "config.json"), patch.dict(os.environ, {}, clear=True),
                        patch.object(claude, "HOME", self.home), patch.object(copilot, "HOME", self.home)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, path, value):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return path


class Claude(Isolated):
    def test_windows_extra_usage_and_saved_resets(self):
        report = claude.parse({
            "five_hour": {"utilization": 12.5, "resets_at": "2025-12-25T12:00:00.000Z"},
            "seven_day": {"utilization": 30, "resets_at": "2025-12-31T00:00:00.000Z"},
            "seven_day_opus": None,
            "limits": [
                {"kind": "weekly_all", "percent": 99, "scope": None},
                {"kind": "weekly_scoped", "percent": 5, "resets_at": 1791800000, "scope": {"model": {"display_name": "Fable"}}},
                {"kind": "weekly_scoped", "percent": 50, "scope": {"model": {"display_name": "All models"}}},
            ],
            "extra_usage": {"is_enabled": True, "monthly_limit": 2000, "used_credits": 763, "currency": "EUR"},
            "cedar_ember": {"eligible": True, "grants": [
                {"resets_left": 2, "paused": False, "starts_at": "2020-01-01T00:00:00Z", "ends_at": "2099-01-01T00:00:00Z"},
                {"resets_left": 1, "paused": True},
                {"resets_left": 1, "paused": False, "ends_at": "2020-01-01T00:00:00Z"},
                {"resets_left": 1, "paused": False, "starts_at": "2099-01-01T00:00:00Z"}]},
        })
        self.assertEqual(lefts(report), {"5 hours": 0.875, "Week": 0.7, "Week, Fable": 0.95, "Extra usage": 0.6185})
        self.assertEqual(one(report, "5 hours")["resetsAt"], at("2025-12-25T12:00:00+00:00"))
        self.assertEqual(one(report, "Week, Fable")["resetsAt"], 1791800000)
        self.assertEqual(one(report, "Extra usage")["money"], "7.63 of 20 EUR")
        self.assertEqual(report["resets"], [{"expiresAt": at("2099-01-01T00:00:00+00:00")}] * 2)

    def test_missing_window_is_absent_and_uncapped_extra_usage_has_no_share(self):
        report = claude.parse({"seven_day": {"utilization": 100}, "extra_usage": {"is_enabled": True, "used_credits": 300}})
        self.assertEqual(lefts(report), {"Week": 0, "Extra usage": None})
        self.assertEqual(one(report, "Extra usage")["money"], "$3.00 used")
        self.assertEqual(claude.parse({"extra_usage": {"is_enabled": False, "used_credits": 1}})["windows"], [])

    def test_spend_wins_over_extra_usage_and_sets_its_own_scale(self):
        report = claude.parse({
            "spend": {"enabled": True, "used": {"amount_minor": 12345, "currency": "USD", "exponent": 3},
                      "limit": {"amount_minor": 50000}},
            "extra_usage": {"is_enabled": True, "used_credits": 1, "monthly_limit": 2}})
        self.assertEqual(one(report, "Extra usage")["money"], "$12.35 of $50.00")

    def test_plan_names(self):
        for kind, tier, name in (("max", "default_claude_max_20x", "Ultra"), ("max", "default_claude_max_5x", "Max"),
                                 ("team", "default_claude_max_5x", "Team Premium"), ("team", "default_raven", "Team"),
                                 ("pro", "default_claude_ai", "Pro")):
            self.assertEqual(claude.plan({"subscriptionType": kind, "rateLimitTier": tier}), name)

    def test_keychain_login_wins_over_a_file_left_behind(self):
        self.write(".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "stale", "expiresAt": 4_000_000_000_000}})
        items = {None: json.dumps({"claudeAiOauth": {"accessToken": "live", "expiresAt": 4_000_000_000_000}})}
        with patch.object(claude.sys, "platform", "darwin"), \
                patch.object(claude, "keychain", lambda service, account: items.get(account, '{"mcpOAuth": {}}')):
            self.assertEqual(claude.login(self.home / ".claude")["accessToken"], "live")
        with patch.object(claude.sys, "platform", "linux"):
            self.assertEqual(claude.login(self.home / ".claude")["accessToken"], "stale")

    def test_signed_out_login_is_no_login(self):
        self.write(".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "", "expiresAt": 0}})
        with patch.object(claude, "keychain", lambda *a: None):
            self.assertIsNone(claude.login(self.home / ".claude"))

    def test_a_refused_login_or_a_broken_server_is_not_asked_twice(self):
        for error in (SignInAgain("no", 401), LimitError("down", 500), RateLimited(60)):
            with patch.object(claude, "request", side_effect=error) as request, self.assertRaises(type(error)):
                claude.usage({})
            self.assertEqual(request.call_count, 1)

    def test_keychain_item_of_a_named_config_folder(self):
        self.assertEqual(claude.service(self.home / ".claude"), "Claude Code-credentials")
        os.environ["CLAUDE_CONFIG_DIR"] = "/Users/u/.claude-work"  # The digest quotio's test expects.
        self.assertEqual(claude.service(Path("/Users/u/.claude-work")), "Claude Code-credentials-87169a1d")

    def test_check_reads_the_login_and_falls_back_to_the_plain_address(self):
        self.write(".claude/.credentials.json", {"claudeAiOauth": {
            "accessToken": "t", "expiresAt": 4_000_000_000_000, "subscriptionType": "max",
            "rateLimitTier": "default_claude_max_5x"}})
        self.write(".claude.json", {"oauthAccount": {"emailAddress": "a@example.invalid"}})

        def reply(url, headers):
            if "cedar_ember" in url:
                raise LimitError("The provider answered with error 400", 400)
            return {"five_hour": {"utilization": 40}}

        with patch.object(claude, "request", reply), patch.object(claude, "keychain", lambda *a: None):
            [report] = claude.check(self.home / ".claude")
        self.assertEqual((report["account"], report["plan"], lefts(report)), ("a@example.invalid", "Max", {"5 hours": 0.6}))

    def test_expired_login_is_not_sent(self):
        self.write(".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "t", "expiresAt": 1000}})
        with patch.object(claude, "request") as request, patch.object(claude, "keychain", lambda *a: None), \
                self.assertRaises(SignInAgain):
            claude.check(self.home / ".claude")
        request.assert_not_called()

    def test_one_account_found_twice_is_shown_once_and_a_failure_hides_nothing(self):
        def check(name):
            if name == "bad":
                raise SignInAgain("expired")
            return [claude.parse({"five_hour": {"utilization": 1 if name != "other" else 2}}, "a@example.invalid")]

        self.assertEqual(len(claude.each(["bad", "one", "again"], check)), 1)
        self.assertEqual(len(claude.each(["one", "other"], check)), 2)
        with self.assertRaises(SignInAgain):
            claude.each(["bad"], check)

    def test_platform_cost_is_in_cents(self):
        data = {"data": [{"results": [{"amount": "1250"}, {"amount": "250"}, {"amount": "50"}]},
                         {"results": [{"amount": "75.00"}]}]}
        report = claude.platform_report(data, datetime(2026, 12, 24, 9, tzinfo=timezone.utc))
        self.assertEqual(one(report, "Month")["money"], "$16.25 spent")
        self.assertEqual(one(report, "Month")["resetsAt"], at("2027-01-01T00:00:00+00:00"))


class Codex(Isolated):
    def test_windows_are_named_by_length_not_slot(self):
        with patch.object(codex, "time", return_value=1_800_000_000):
            lone = codex.parse({"rate_limit": {"primary_window": {
                "used_percent": 30, "limit_window_seconds": 604800, "reset_after_seconds": 100}}})
        self.assertEqual(lefts(lone), {"Week": 0.7})
        self.assertEqual(one(lone, "Week")["resetsAt"], 1_800_000_100)
        swapped = codex.parse({"rate_limit": {
            "primary_window": {"used_percent": 70, "limit_window_seconds": 604800},
            "secondary_window": {"used_percent": 20, "limit_window_seconds": 18000}}})
        self.assertEqual([(w["name"], round(w["left"], 2)) for w in swapped["windows"]], [("5 hours", 0.8), ("Week", 0.3)])

    def test_model_limit_credit_cap_balance_and_resets(self):
        report = codex.parse(
            {"plan_type": "team",
             "additional_rate_limits": [{"limit_name": "GPT-5.3-Codex-Spark", "rate_limit": {
                 "primary_window": {"used_percent": 10, "limit_window_seconds": 18000}}}],
             "spend_control": {"individual_limit": {"limit": "25000", "used": "8000", "reset_at": 1793520000}},
             "credits": {"has_credits": True, "balance": "1500"},
             "rate_limit_reset_credits": {"available_count": 1}},
            {"available_count": 2, "credits": [
                {"status": "redeemed", "expires_at": "2031-01-01T00:00:00Z"},
                {"status": "available", "expires_at": "2030-01-01T00:00:00Z"}]})
        self.assertEqual(lefts(report), {"5 hours, GPT-5.3-Codex-Spark": 0.9, "Month credits": 0.68, "Credits": None})
        self.assertEqual(one(report, "Month credits")["money"], "8,000 of 25,000 credits")
        self.assertEqual(one(report, "Month credits")["resetsAt"], 1793520000)
        self.assertEqual(one(report, "Credits")["money"], "1,500 credits left")
        self.assertEqual(report["resets"], [{"expiresAt": at("2030-01-01T00:00:00+00:00")}, {"expiresAt": None}])

    def test_an_expired_reset_is_not_offered(self):
        report = codex.parse({}, {"available_count": 2, "credits": [
            {"status": "available", "expires_at": "2020-01-01T00:00:00Z"},
            {"status": "available", "expires_at": "2099-01-01T00:00:00Z"}]})
        self.assertEqual(report["resets"], [{"expiresAt": at("2099-01-01T00:00:00+00:00")}])

    def test_plan_names(self):
        for kind, name in (("prolite", "Pro Lite"), ("plus", "Plus"), ("enterprise_cbp_usage_based", "Enterprise"),
                           ("self_serve_business_usage_based", "Business")):
            self.assertEqual(codex.plan(kind), name)

    def test_api_key_login_has_no_plan(self):
        self.write("auth.json", {"OPENAI_API_KEY": "k", "tokens": None})
        with self.assertRaisesRegex(SignInAgain, "API key"):
            codex.check(self.home)

    def test_credit_cap_from_remaining_percent_and_credits_switched_off(self):
        report = codex.parse({"rate_limit": {"individual_limit": {"limit": 100, "remaining_percent": 25}},
                              "credits": {"has_credits": False, "balance": "0"}})
        self.assertEqual(lefts(report), {"Month credits": 0.25})

    def test_check_sends_the_account_and_refuses_an_expired_login(self):
        identity = jwt({"https://api.openai.com/profile": {"email": "a@example.invalid"}})
        auth = {"tokens": {"access_token": jwt({"exp": 4_000_000_000}), "account_id": "acct", "id_token": identity}}
        self.write("auth.json", auth)
        with patch.object(codex, "request", return_value={}) as request:
            [report] = codex.check(self.home)
        self.assertEqual(report["account"], "a@example.invalid")
        self.assertEqual(request.call_args.args[1]["ChatGPT-Account-Id"], "acct")
        auth["tokens"]["access_token"] = jwt({"exp": 1})
        self.write("auth.json", auth)
        with self.assertRaises(SignInAgain):
            codex.check(self.home)


class Copilot(Isolated):
    def test_paid_quotas_skip_the_unlimited_and_the_absent(self):
        report = copilot.parse({"copilot_plan": "pro", "quota_reset_date": "2026-09-01", "quota_snapshots": {
            "premium_interactions": {"entitlement": "100", "remaining": "75"},
            "chat": {"unlimited": True, "percent_remaining": 100},
            "completions": {"entitlement": 0, "remaining": 0, "percent_remaining": 0}}})
        self.assertEqual(lefts(report), {"Premium requests": 0.75})
        self.assertEqual(one(report, "Premium requests")["resetsAt"], at("2026-09-01T00:00:00+00:00"))

    def test_ended_subscription_says_so(self):
        with self.assertRaisesRegex(LimitError, "ended"):
            copilot.parse({"access_type_sku": "subscription_ended", "quota_snapshots": {"chat": {"unlimited": True}}})

    def test_free_plan_counts_what_is_left(self):
        report = copilot.parse({"monthly_quotas": {"chat": 100, "completions": 2000},
                                "limited_user_quotas": {"chat": 60, "completions": 500}})
        self.assertEqual(lefts(report), {"Chat": 0.6, "Completions": 0.25})

    def test_token_billing_ignores_a_full_quota_with_an_overage(self):
        report = copilot.parse({"token_based_billing": True, "quota_snapshots": {"premium_interactions": {
            "entitlement": 300, "remaining": 300, "percent_remaining": 100, "overage_count": 4, "credits_used": 0}}})
        self.assertEqual(report["windows"], [])
        spent = copilot.parse({"token_based_billing": True, "quota_snapshots": {
            "premium_interactions": {"entitlement": 0, "remaining": 0, "percent_remaining": 100, "credits_used": 31}}})
        self.assertEqual(one(spent, "Credits")["money"], "31 credits used")

    def test_logins_take_the_active_account_and_only_github_hosts(self):
        self.write(".config/github-copilot/apps.json", {
            "github.com:Iv1.app": {"oauth_token": "plugin"}, "evil.example:Iv1.app": {"oauth_token": "no"}})
        self.write("gh/hosts.yml", "acme.ghe.com:\n    oauth_token: active\n    users:\n        old:\n"
                                   "            oauth_token: stale\n    user: new\n")
        os.environ["GH_CONFIG_DIR"] = str(self.home / "gh")
        with patch.object(copilot, "keychain", lambda *a: None):
            self.assertEqual(copilot.logins(), [("github.com", "plugin"), ("acme.ghe.com", "active")])


class Gemini(Isolated):
    def test_closed_account_is_told_so_and_a_plain_refusal_is_not(self):
        login = self.write("oauth_creds.json", {"access_token": "t", "expiry_date": 4_000_000_000_000})
        closed = {"currentTier": {"id": "free-tier"}, "ineligibleTiers": [{"reasonCode": "UNSUPPORTED_CLIENT"}]}
        for assist, message in ((closed, "Antigravity"), ({**closed, "paidTier": {"name": "AI Pro"}}, "refused")):
            with patch.object(gemini, "LOGIN", login), patch.object(gemini, "optional", return_value=assist), \
                    patch.object(gemini, "request", side_effect=SignInAgain("refused", 403)), \
                    self.assertRaisesRegex(LimitError, message):
                gemini.fetch()

    def test_api_key_user_and_broken_settings(self):
        login, settings = self.write("oauth_creds.json", {}), self.write("settings.json", "{ // a comment\n}")
        with patch.object(gemini, "LOGIN", login), patch.object(gemini, "SETTINGS", settings):
            self.assertTrue(gemini.found())
            self.write("settings.json", {"security": {"auth": {"selectedType": "gemini-api-key"}}})
            self.assertFalse(gemini.found())

    def test_a_model_keeps_its_lowest_bucket(self):
        report = gemini.parse(
            {"buckets": [
                {"modelId": "gemini-2.5-flash", "remainingFraction": 0.4, "resetTime": "2025-01-02T00:00:00Z"},
                {"modelId": "gemini-2.5-flash", "remainingFraction": 0.9, "resetTime": "2025-01-01T00:00:00Z"},
                {"modelId": "gemini-2.5-pro", "remainingFraction": 0.6}]},
            {"currentTier": {"id": "free-tier"}}, {"email": "a@example.invalid", "hd": "example.invalid"})
        self.assertEqual(lefts(report), {"Day, gemini-2.5-flash": 0.4, "Day, gemini-2.5-pro": 0.6})
        self.assertEqual(one(report, "Day, gemini-2.5-flash")["resetsAt"], at("2025-01-02T00:00:00+00:00"))
        self.assertEqual(report["plan"], "Workspace")


class Antigravity(unittest.TestCase):
    GROUPS = {"groups": [{"displayName": "Gemini", "buckets": [
        {"window": "5h", "remainingFraction": 0.25, "resetTime": "2026-10-27T01:00:00Z"},
        {"window": "weekly", "remainingFraction": 0.5, "resetTime": "1970-01-01T00:00:00Z"},
        {"window": "weekly", "remainingFraction": 0.1, "disabled": True}]}]}

    def test_groups_skip_disabled_and_treat_1970_as_no_reset(self):
        hours, week = antigravity.parse(self.GROUPS)
        self.assertEqual((hours["name"], hours["left"], hours["duration"]), ("5 hours, Gemini", 0.25, 18000))
        self.assertEqual((week["name"], week["left"], week["resetsAt"]), ("Week, Gemini", 0.5, None))

    def test_only_a_bad_login_stops_before_the_second_address(self):
        token = {"token": {"access_token": "t", "expiry": "2099-01-01T00:00:00.123456789+05:30"}}
        saved = "go-keyring-base64:" + base64.b64encode(json.dumps(token).encode()).decode()

        def detail(url, headers, body=None):
            return {"email": "a@example.invalid"} if "userinfo" in url else {"paidTier": {"name": "Pro"}}

        with patch.object(antigravity, "keychain", return_value=saved), patch.object(antigravity, "optional", detail), \
                patch.object(antigravity, "request") as request:
            for first in (SignInAgain("refused", 403), LimitError("down", 500), {"groups": []}):
                request.side_effect = [first, self.GROUPS]
                [report] = antigravity.fetch()
                self.assertEqual((report["account"], report["plan"], len(report["windows"])), ("a@example.invalid", "Pro", 2))
            for first in (SignInAgain("refused", 401), RateLimited(60)):
                request.side_effect = [first, self.GROUPS]
                with self.assertRaises(type(first)):
                    antigravity.fetch()


def batch(*benefits):
    return ")]}'\n\n123\n" + json.dumps([["wrb.fr", "Ro0AYc", json.dumps([list(benefits)]), None]])


def benefit(expiry, *money):
    return [19] + [None] * 8 + [[None, [expiry], None, None, None, None, list(money)]]


class GoogleDeveloper(unittest.TestCase):
    CREDIT = benefit(4_000_000_000, ["USD", 10], ["USD", 7, 500_000_000])

    def test_credit_left_leaves_out_the_expired(self):
        credit = google_developer.parse(google_developer.answer(
            batch(self.CREDIT, benefit(1000, ["USD", 100], ["USD", 100]))))
        self.assertEqual(credit["left"], 0.75)
        self.assertTrue(credit["money"].startswith("$2.50 of $10.00, expires "))

    def test_unclaimed_credit_and_no_credit(self):
        waiting = google_developer.parse([benefit(4_000_000_000, ["USD", 10])])
        self.assertEqual(waiting["money"], "Not applied to a billing account")
        self.assertIsNone(google_developer.parse([]))

    def test_a_refused_account_number_ends_the_search_without_losing_what_was_found(self):
        def request(url, headers, body=None, read=None):
            if "authuser=1" in url:
                raise LimitError("The provider sent the request to another site", 302)
            if body:
                return batch(benefit(4_000_000_000, ["USD", 10]))
            return '{"SNlM0e":"at","oPEP7c":"a@example.invalid"}'

        with patch.object(google_developer, "request", request):
            [report] = google_developer.fetch("Cookie: SID=x")
        self.assertEqual(report["account"], "a@example.invalid")
        with patch.object(google_developer, "request", side_effect=LimitError("signed out", 302)), \
                self.assertRaises(SignInAgain):
            google_developer.fetch("SID=x")
        with patch.object(google_developer, "request", side_effect=LimitError("down", 500)), \
                self.assertRaisesRegex(LimitError, "down"):
            google_developer.fetch("SID=x")


def quota(value, name="aiplatform.googleapis.com/requests", **labels):
    return {"metric": {"labels": {"quota_metric": name, **labels}}, "resource": {"labels": {"location": "us-central1"}},
            "points": [{"value": {"int64Value": str(value)}}]}


class Vertex(Isolated):
    def test_a_missing_role_is_not_an_expired_login(self):
        login = self.write("adc.json", {"project_id": "p"})
        for code, kind in ((403, LimitError), (401, SignInAgain)):
            with patch.object(vertex, "credentials_file", return_value=login), \
                    patch.object(vertex, "access_token", return_value="t"), \
                    patch.object(vertex, "request", side_effect=SignInAgain("refused", code)), \
                    self.assertRaises(LimitError) as caught:
                vertex.fetch()
            self.assertIs(type(caught.exception), kind)

    def test_highest_share_and_a_usage_row_without_a_limit_name(self):
        report = vertex.parse(
            [quota(25, limit_name="a"), quota(1, "aiplatform.googleapis.com/tokens")],
            [quota(100, limit_name="a"), quota(2, "aiplatform.googleapis.com/tokens", limit_name="only")])
        self.assertEqual(lefts(report), {"Quota, tokens": 0.5})

    def test_two_possible_limits_are_not_guessed_between(self):
        with self.assertRaises(LimitError):
            vertex.parse([quota(1)], [quota(10, limit_name="a"), quota(20, limit_name="b")])


class Cursor(Isolated):
    SUMMARY = {
        "membershipType": "pro", "billingCycleStart": "2026-09-01T00:00:00.000Z",
        "billingCycleEnd": "2026-10-01T00:00:00.000Z",
        "individualUsage": {"plan": {"used": 1500, "limit": 5000, "totalPercentUsed": 30.0},
                            "onDemand": {"enabled": True, "used": 500, "limit": 10000}},
        "teamUsage": {"onDemand": {"enabled": True, "used": 2000, "limit": 50000}}}

    def test_percentages_and_on_demand_cents(self):
        report = cursor.parse(self.SUMMARY, {}, "")
        self.assertEqual(lefts(report), {"Month": 0.7, "On-demand": 0.95, "Team on-demand": 0.96})
        self.assertEqual(one(report, "On-demand")["money"], "$5.00 of $100.00")
        self.assertEqual(one(report, "Month")["duration"], 30 * 86400)
        self.assertEqual(one(report, "Month")["resetsAt"], at("2026-10-01T00:00:00+00:00"))

    def test_two_pools_without_a_total_are_shown_apart(self):
        report = cursor.parse({"individualUsage": {"plan": {"autoPercentUsed": 0.5, "apiPercentUsed": 40}}}, {}, "")
        self.assertEqual(lefts(report), {"Month, Auto": 0.995, "Month, API": 0.6})

    def test_team_seat_without_percentages_uses_the_pool(self):
        report = cursor.parse({"individualUsage": {}, "teamUsage": {"pooled": {"used": 25, "limit": 100}}}, {}, "")
        self.assertEqual(lefts(report), {"Month": 0.75})

    def test_request_plan_uses_requests_not_percent(self):
        report = cursor.parse(self.SUMMARY, {"gpt-4": {"numRequests": 120, "numRequestsTotal": 240, "maxRequestUsage": 500}}, "")
        self.assertEqual(one(report, "Month")["money"], "240 of 500 requests")
        self.assertEqual(lefts(report)["Month"], 0.52)

    def sign_in(self, token):
        path = self.write("Cursor/User/globalStorage/state.vscdb", "")
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE ItemTable (key TEXT, value BLOB)")
        db.execute("INSERT INTO ItemTable VALUES ('cursorAuth/accessToken', ?)", (token,))
        db.commit()
        db.close()
        patcher = patch.object(vscode, "app_support", lambda name: self.home / name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_app_login_becomes_the_web_cookie(self):
        token = jwt({"sub": "auth0|user_1", "exp": 4_000_000_000})
        self.sign_in(token)
        with patch.object(cursor, "request", return_value=self.SUMMARY) as request, \
                patch.object(cursor, "optional", return_value={}) as optional:
            cursor.from_app()
        self.assertEqual(request.call_args.args[1], {"Cookie": f"WorkosCursorSessionToken=user_1%3A%3A{token}"})
        self.assertTrue(optional.call_args.args[0].endswith("usage?user=user_1"))

    def test_encrypted_and_expired_logins_are_not_sent(self):
        for token, kind in (("cursor-safe-storage:abc", LimitError), (jwt({"sub": "u", "exp": 1}), SignInAgain)):
            with self.subTest(kind), tempfile.TemporaryDirectory() as temp:
                self.home = Path(temp)
                self.sign_in(token)
                with patch.object(cursor, "request") as request, self.assertRaises(kind):
                    cursor.from_app()
                request.assert_not_called()

    def test_grok_bot_uses_the_cursor_login(self):
        token = jwt({"sub": "u", "exp": 4_000_000_000})
        self.sign_in(token.encode())
        reply = {"usagePercent": 30, "nextResetTimestampUtc": "2026-09-20T14:56:21.487Z"}
        with patch.object(grokbot, "request", return_value=reply) as request:
            [report] = grokbot.fetch()
        self.assertEqual(request.call_args.args[1]["Authorization"], f"Bearer {token}")
        self.assertEqual(lefts(report), {"Week": 0.7})
        self.assertEqual(one(report, "Week")["resetsAt"], at("2026-09-20T14:56:21.487+00:00"))
        for refusal in ({"usesPooledEnterpriseAllowance": True}, {"hasNonZeroIncludedLimit": False, "usagePercent": 0}):
            with self.assertRaises(LimitError):
                grokbot.parse(refusal)


if __name__ == "__main__":
    unittest.main()
