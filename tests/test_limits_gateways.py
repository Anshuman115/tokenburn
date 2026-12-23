"""Limit checks of model hosts and gateways. The replies are cut down from the tests of the projects named in each module."""
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from limits import (
    bedrock,
    bifrost,
    chutes,
    clawrouter,
    crof,
    deepinfra,
    fireworks,
    huggingface,
    litellm,
    llmproxy,
    mistral,
    neuralwatt,
    ollama,
    openai,
    opencode,
    opendesign,
    openrouter,
    perplexity,
    poe,
    sub2api,
    synthetic,
    venice,
    zenmux,
)
from limits.common import LimitError, RateLimited, SignInAgain
from tests.provider import check, left, money, provider, times

NOW = datetime(2026, 1, 10, tzinfo=timezone.utc).timestamp()


def at(year, month, day=1):
    return datetime(year, month, day, tzinfo=timezone.utc).timestamp()


class Chutes(unittest.TestCase):
    ROLLING = {"requests": 40, "limit": 100, "window_minutes": 240, "reset_at": "2026-06-13T18:00:00Z", "unit": "requests"}
    MONTHLY = {"used": 250, "limit": 1000, "resets_at": "2026-07-01T00:00:00Z", "unit": "credits"}

    def check(self, replies):
        return check(chutes, replies, CHUTES_API_KEY="k")

    def test_subscription(self):
        out = self.check({"subscription_usage": {"data": {"subscription": {"active": True, "plan_name": "Pro"},
                                                          "monthly": self.MONTHLY, "rolling_window": self.ROLLING}}})
        self.assertEqual(money(out), {"4 hours": "40 of 100 requests", "Month": "250 of 1,000 credits"})
        self.assertEqual((out["plan"], times(out)["Month"]), ("Pro", (at(2026, 7), None)))

    def test_one_percent_is_not_all_of_it(self):
        self.assertEqual(left(chutes_report({"rolling_window": {"usage_percent": 1}})), {"4 hours": 0.99})
        self.assertEqual(left(chutes_report({"rolling_window": {"percent_remaining": 1}})), {"4 hours": 0.01})

    def test_a_missing_window_comes_from_the_quotas(self):
        out = self.check({"subscription_usage": {"monthly": self.MONTHLY}, "me/quotas": {"rolling_window": self.ROLLING}})
        self.assertEqual(left(out), {"Month": 0.75, "4 hours": 0.6})

    def test_one_failed_quota_does_not_hide_the_others(self):
        quotas = [{"chute_id": "0", "quota": 100}, {"chute_id": "a/b", "quota": 200}]
        out = self.check({"subscription_usage": {"subscription": {"active": False, "status": "free"}},
                          "me/quotas": {"quotas": {"metadata": True}, "data": quotas},
                          "quota_usage/0": 500, "quota_usage/a%2Fb": {"quota": 200, "used": 50}})
        self.assertEqual((money(out), out["plan"]), ({"Quota": "50 of 200 credits"}, "No active subscription"))

    def test_nothing_to_show(self):
        with provider({"subscription_usage": {"subscription": {"active": False}}}, CHUTES_API_KEY="k"):
            self.assertRaisesRegex(LimitError, "no active subscription", chutes.SOURCES[0].fetch)


def chutes_report(body):
    return check(chutes, {"subscription_usage": body}, CHUTES_API_KEY="k")


class Synthetic(unittest.TestCase):
    SEARCH = {"hourly": {"limit": 250, "requests": 5, "renewsAt": "2026-04-17T04:00:00Z"}}

    def test_a_weekly_plan_replaces_the_older_counters(self):
        out = synthetic.parse({"subscription": {"limit": 500, "requests": 0}, "search": self.SEARCH,
                               "rollingFiveHourLimit": {"max": 100, "remaining": 40},
                               "planWeeklyLimit": {"percentRemaining": 0.5, "nextRegenAt": "2026-10-31T12:14:13.000Z"}})
        self.assertEqual(left(out), {"Week": 0.005, "Search, hourly": 0.98})
        # The next regeneration gives back a few percent. It is not a reset.
        self.assertEqual(times(out)["Week"], (None, 604800))
        self.assertEqual(times(out)["Search, hourly"][0], datetime(2026, 4, 17, 4, tzinfo=timezone.utc).timestamp())

    def test_older_plans(self):
        out = synthetic.parse({"rollingFiveHourLimit": {"max": 100, "remaining": 40, "nextTickAt": "2026-04-17T04:00:00Z"},
                               "weeklyTokenLimit": {"percentRemaining": 98.0, "maxCredits": "$36.00",
                                                    "remainingCredits": "$27.00"}})
        self.assertEqual(money(out), {"5 hours": "60 of 100 requests", "Week": "$9.00 of $36.00"})
        self.assertIsNone(times(out)["5 hours"][0])
        self.assertEqual(left(synthetic.parse({"weeklyTokenLimit": {"percentRemaining": 98}})), {"Week": 0.98})

    def test_the_retired_counter_only_stands_alone(self):
        retired = {"subscription": {"limit": 500, "requests": 10}}
        self.assertEqual(left(synthetic.parse(retired)), {"Requests": 0.98})
        self.assertEqual(left(synthetic.parse({**retired, "search": self.SEARCH})), {"Search, hourly": 0.98})


class Hosts(unittest.TestCase):
    def test_venice(self):
        out = check(venice, {"billing/balance": {"canConsume": True, "balances": {"diem": "25", "usd": 4},
                                                 "diemEpochAllocation": "100"}}, VENICE_API_KEY="k")
        self.assertEqual(money(out), {"DIEM balance": "75 of 100 DIEM", "USD balance": "$4.00 left"})

    def test_venice_inference_key_reads_the_rate_limit_reply(self):
        data = {"accessPermitted": False, "nextEpochBegins": "2026-02-01T00:00:00Z",
                "balances": {"USD": "0", "DIEM": "2.5", "BUNDLED_CREDITS": 7}}
        out = check(venice, {"billing/balance": 401, "rate_limits": {"data": data}}, VENICE_API_KEY="k")
        self.assertEqual(money(out), {"API calls": "No balance for API calls", "DIEM balance": "2.50 DIEM left",
                                      "USD balance": "$0.00 left", "Bundled credits": "$7.00 left"})
        self.assertEqual(times(out)["DIEM balance"], (at(2026, 2), None))

    def test_poe_and_crof(self):
        out = check(poe, {"current_balance": {"current_point_balance": "1500.5"}}, POE_API_KEY="k")
        self.assertEqual(money(out), {"Points": "1,500.50 points left"})
        out = check(crof, {"usage_api/": {"credits": 2.5, "requests_plan": 500, "usable_requests": 400}}, CROF_API_KEY="k")
        self.assertEqual(money(out), {"Requests": "100 of 500 requests", "Credits": "$2.50 left"})

    def test_deepinfra_nets_unbilled_spend_and_reads_cents(self):
        out = deepinfra.parse({"stripe_balance": -10, "recent": 2, "limit": 20}, {"months": [{"total_cost": 500}]})
        self.assertEqual(money(out), {"Balance": "$8.00 left", "Spending limit": "$2.00 of $20.00", "Month": "$5.00 spent"})
        owing = deepinfra.parse({"stripe_balance": 3, "recent": -1, "suspended": True}, {"months": []})
        self.assertEqual(money(owing), {"Account": "Suspended", "Balance": "$3.00 owed", "Month": "$0.00 spent"})

    def test_fireworks_adds_units_and_nanos_per_currency(self):
        item = {"totalCost": {"units": "1", "nanos": 500000000, "currencyCode": "USD"}}
        out = fireworks.parse({"lineItems": [item, item, {"totalCost": {"units": "9", "currencyCode": "EUR"}}]})
        self.assertEqual([w["money"] for w in out["windows"]], ["$3.00 spent", "9.00 EUR spent"])

    def test_fireworks_does_not_guess_the_account(self):
        for reply in ({"accounts": [{"name": "accounts/a"}], "nextPageToken": "more"}, {"accounts": []}):
            with provider({"v1/accounts": reply}, FIREWORKS_API_KEY="k"):
                self.assertRaisesRegex(LimitError, "account ID", fireworks.SOURCES[0].fetch)
        with provider({"v1/accounts": {"accounts": [{"name": "accounts/a"}]}}):
            self.assertEqual(fireworks.only_account("k"), "a")

    def test_neuralwatt(self):
        out = neuralwatt.parse({
            "balance": {"total_credits_usd": 10, "credits_used_usd": 4},
            "subscription": {"plan": "pro_energy", "kwh_included": 20, "kwh_used": 5,
                             "current_period_start": "2026-01-01T00:00:00Z", "current_period_end": "2026-01-31T00:00:00Z"},
            "key": {"allowance": {"limit_usd": 5, "spent_usd": 1, "period": "daily", "blocked": True}}})
        self.assertEqual(money(out), {"Balance": "$6.00 left", "Energy": "5 of 20 kWh", "Key allowance, daily": "Blocked"})
        self.assertEqual((out["plan"], times(out)["Energy"]), ("Pro Energy", (at(2026, 1, 31), 30 * 86400)))

    def test_neuralwatt_free_energy_and_monthly_energy_of_a_yearly_plan(self):
        out = neuralwatt.parse({
            "balance": {"credits_remaining_usd": 9}, "usage": {"current_month": {"cost_usd": "10.10"}},
            "daily_free_energy": {"kwh_included": "0.2", "kwh_remaining": 0.15, "reset_at": "2026-01-11T00:00:00Z"},
            "subscription": {"kwh_used": 1, "kwh_included": 4, "kwh_reset_date": "2026-02-01T00:00:00Z",
                             "current_period_end": "2027-01-01T00:00:00Z"}})
        self.assertEqual(left(out), {"Balance": None, "Energy": 0.75, "Free energy, daily": 0.75, "Month": None})
        self.assertEqual(times(out)["Energy"][0], at(2026, 2))
        self.assertRaises(LimitError, neuralwatt.parse, {"balance": {}})

    def test_huggingface_subtracts_the_included_amount(self):
        usage = {"usage": {"inferenceProviders": {"usedNanoUsd": 3e9, "includedNanoUsd": 2e9, "limitNanoUsd": 4e9}}}
        out = huggingface.parse(usage, {"base": 600, "current": 450}, {"name": "someone", "isPro": True})
        self.assertEqual(money(out), {"Month": "$1.00 of $4.00", "ZeroGPU": "7.5 of 10.0 min left"})
        self.assertEqual((left(out)["ZeroGPU"], out["plan"]), (0.75, "PRO"))
        self.assertEqual(list(left(huggingface.parse(usage, {}, {}))), ["Month"])

    def test_perplexity_spends_monthly_first_and_ignores_expired_bonus(self):
        def grant(kind, cents, expires=None):
            return {"type": kind, "amount_cents": cents, "expires_at_ts": expires}

        out = check(perplexity, {"source=default": {
            "total_usage_cents": 1600, "current_period_purchased_cents": 500, "renewal_date_ts": NOW, "credit_grants": [
                grant("recurring", 1000), grant("purchased", 500), grant("promotional", 400, time.time() + 60),
                grant("promotional", 100, time.time() - 60)]}}, PERPLEXITY_COOKIE="a=b")
        self.assertEqual(money(out), {"Month": "1,000 of 1,000 credits", "Purchased credits": "500 of 500 credits",
                                      "Bonus credits": "100 of 400 credits"})

    def test_perplexity_organisation_is_what_the_own_credits_do_not_cover(self):
        out = perplexity.parse({"total_usage_cents": 0, "credit_grants": [{"type": "purchased", "amount_cents": 100}],
                                "org_pool_draws_cents": 50, "balance_cents": 250})
        self.assertEqual(money(out)["Organization credits"], "50 of 200 credits")
        self.assertRaises(LimitError, perplexity.parse, {"total_usage_cents": 0, "credit_grants": []})


class Providers(unittest.TestCase):
    def test_openrouter_works_with_either_reply(self):
        key = {"data": {"limit": 10, "limit_remaining": 4, "usage_monthly": 6}}
        out = check(openrouter, {"v1/credits": 403, "v1/key": key}, OPENROUTER_API_KEY="k")
        self.assertEqual(money(out), {"Key limit": "$6.00 of $10.00"})
        credits = {"data": {"total_credits": 20, "total_usage": 5}}
        out = check(openrouter, {"v1/credits": credits, "v1/key": 500}, OPENROUTER_API_KEY="k")
        self.assertEqual(money(out), {"Credits": "$15.00 left"})
        for replies, error in (({"v1/credits": 401, "v1/key": 401}, SignInAgain), ({"v1/credits": 429}, RateLimited)):
            with provider(replies, OPENROUTER_API_KEY="k"):
                self.assertRaises(error, openrouter.SOURCES[0].fetch)

    def test_openrouter_capped_key_counts_the_usage_of_its_reset_window(self):
        out = openrouter.parse({}, {"data": {"limit": 10, "limit_reset": "weekly", "usage": 50, "usage_weekly": 2}})
        self.assertEqual(money(out), {"Key limit, weekly": "$2.00 of $10.00"})

    def test_openrouter_spend_of_an_uncapped_key(self):
        key = {"limit": None, "usage": 50, "usage_monthly": 6}
        self.assertEqual(money(openrouter.parse({}, {"data": key})), {"Month": "$6.00 spent with this key"})
        credits = {"data": {"total_credits": 20, "total_usage": 5}}
        self.assertEqual(money(openrouter.parse(credits, {"data": {**key, "is_management_key": True}})), {"Credits": "$15.00 left"})

    def test_openai_adds_all_pages(self):
        pages = [{"data": [{"results": [{"amount": {"value": 1.25, "currency": "usd"}}]}], "has_more": True, "next_page": "p2"},
                 {"data": [{"results": [{"amount": {"value": "2", "currency": "usd"}}]}], "has_more": False}]
        with mock.patch.object(openai, "request", side_effect=pages) as ask:
            [out] = openai.fetch("k")
        self.assertIn("page=p2", ask.call_args.args[0])
        self.assertEqual(money(out), {"Last 30 days": "$3.25 spent"})

    def test_bedrock_signature_matches_botocore(self):
        """The expected header is what botocore's SigV4Auth produces for the same request."""
        now = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        headers = bedrock.signed(b'{"a": 1}', "AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", None, now)
        self.assertEqual(headers["authorization"],
                         "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20260110/us-east-1/ce/aws4_request, "
                         "SignedHeaders=content-type;host;x-amz-date;x-amz-target, "
                         "Signature=2fcad5a4098ffd9280f726b54203ee44e961ac0d30c40f63a869485da18badb7")

    def test_bedrock_counts_only_bedrock_and_is_asked_rarely(self):
        def group(service, amount):
            return {"Keys": [service], "Metrics": {"UnblendedCost": {"Amount": amount}}}

        groups = [group("Amazon Bedrock", "1.5"), group("Amazon EC2", "9"), group("Claude (Amazon Bedrock Edition)", "2")]
        out = check(bedrock, {"amazonaws.com/": {"ResultsByTime": [{"Groups": groups}]}},
                    AWS_ACCESS_KEY_ID="a", AWS_SECRET_ACCESS_KEY="s")
        self.assertEqual(money(out), {"Month": "$3.50 spent"})
        self.assertGreaterEqual(bedrock.SOURCES[0].every, 6 * 3600)  # AWS bills every request.

    def test_ollama_balance(self):
        out = ollama.parse({"included": {"balance_usd": "52.50", "allowance_usd": "60",
                                         "period": {"until": "2026-10-01T00:00:00Z"}}, "purchased": {"balance_usd": "18.25"}})
        self.assertEqual(money(out), {"Month": "$7.50 of $60.00", "Credits": "$18.25 left"})
        older = {"included": {"session": {"remaining_percent": 100}, "weekly": {"remaining_percent": 84.96}}}
        self.assertEqual(left(ollama.parse(older)), {"5 hours": 1, "Week": 0.8496})

    def test_opendesign(self):
        usage = {"workspaceId": "w-1", "eligible": True, "tier": "pro",
                 "windows": [{"durationSeconds": 604800, "usedCredits": "25", "limitCredits": "100"}]}
        out = check(opendesign, {"workspaces/current": {"workspaceId": "w-1"}, "w-1/billing/coding-plan-usage": usage},
                    OPENDESIGN_COOKIE="a=b")
        self.assertEqual(money(out), {"Week": "25 of 100 credits"})
        self.assertRaises(LimitError, opendesign.parse, {"workspaceId": "w-2"}, usage)
        for id in ("../billing", "ä"):
            with provider({"workspaces/current": {"workspaceId": id}}, OPENDESIGN_COOKIE="a=b") as asked:
                self.assertRaises(LimitError, opendesign.SOURCES[0].fetch)
            self.assertEqual(len(asked), 1)

    def test_mistral_percentage_is_of_a_hundred_and_empty_budgets_are_skipped(self):
        out = mistral.parse({"api_budget": {"usage_percentage": 25, "initial_budget": 40, "currency": "EUR", "reset_at": None},
                             "vibe_budget": {"usage_percentage": 0, "initial_budget": 0, "currency": "EUR"}})
        self.assertEqual((left(out), money(out)), ({"API budget": 0.75}, {"API budget": "10.00 of 40.00 EUR"}))


class OpenCode(unittest.TestCase):
    def test_go(self):
        reply = {"usage": {key: {"percent": percent, "resetsAt": "2026-01-11T00:00:00Z"}
                           for key, percent in (("rolling", 10), ("weekly", 1), ("monthly", 100))}}
        self.assertEqual(left(opencode.go(reply)), {"5 hours": 0.9, "Week": 0.99, "Month": 0})

    def test_key_from_the_auth_file_and_then_the_database(self):
        with tempfile.TemporaryDirectory() as tmp, provider({}, XDG_DATA_HOME=tmp):
            data = Path(tmp) / "opencode"
            data.mkdir()
            (data / "auth.json").write_text('{"opencode-go": {"type": "api", "key": "from-file"}}')
            self.assertEqual(opencode.saved_login(), {"Authorization": "Bearer from-file"})
            with closing(sqlite3.connect(data / "opencode.db")) as db, db:
                db.execute("CREATE TABLE credential (integration_id TEXT, value TEXT, active INTEGER)")
                db.executemany("INSERT INTO credential VALUES (?, ?, ?)",
                               [("opencode", '{"type": "key", "key": "zen"}', 1),
                                ("opencode-go", '{"type": "key", "key": "old"}', 0),
                                ("opencode-go", '{"type": "key", "key": "go"}', 1)])
            self.assertEqual(opencode.saved_login(), {"Authorization": "Bearer go"})

    def login(self, **login):
        login = {"type": "oauth", "access": "a", "expires": (time.time() + 60) * 1000, **login}
        return opencode.active_login([{"integration_id": "opencode-go", "value": json.dumps(login)}])

    def test_browser_login_names_its_organisation(self):
        self.assertEqual(self.login(metadata={"orgID": "org", "server": "https://opencode.ai"}),
                         {"Authorization": "Bearer a", "x-opencode-org-id": "org"})

    def test_login_that_is_expired_or_for_another_server_is_not_used(self):
        self.assertRaises(SignInAgain, self.login, expires=1000)
        self.assertRaises(LimitError, self.login, metadata={"server": "https://opencode.example.com"})

    def test_zen_money_is_in_hundred_millionths(self):
        billing = {"billingMode": "prepaid", "mode": "pay-as-you-go", "balanceMicroCents": "1250000000"}
        out = opencode.zen(billing, {"totalCostMicroCents": "300000000"})
        self.assertEqual(money(out), {"Balance": "$12.50 left", "Last 30 days": "$3.00 spent"})
        seat = {"billingMode": "seat", "mode": "invoiceable"}
        self.assertEqual(money(opencode.zen(seat, {"totalCostMicroCents": 0})), {"Last 30 days": "$0.00 spent"})

    def test_zen_shows_the_workspaces_that_answer(self):
        def request(url, headers):
            if url.endswith("/orgs"):
                return [{"id": "closed"}, {"id": "open"}]
            if headers["x-org-id"] == "closed":
                raise LimitError("no")
            return {"totalCostMicroCents": "0"}

        with mock.patch.object(opencode, "request", request):
            self.assertEqual([out["account"] for out in opencode.fetch_zen("a=b")], ["open"])


class LiteLLM(unittest.TestCase):
    def check(self, replies):
        return check(litellm, replies, LITELLM_API_KEY="k", LITELLM_URL="https://gw.example.com/v1")

    def test_the_keys_budget_and_only_its_own_team(self):
        out = self.check({
            "gw.example.com/key/info": {"info": {"spend": 1, "max_budget": 4, "budget_reset_at": "2026-02-01T00:00:00",
                                                 "user_id": "u", "team_id": "t1"}},
            "user/info?user_id=u": {"user_info": {"spend": 2, "max_budget": 8},
                                    "teams": [{"team_id": "t2", "spend": 9}, {"team_id": "t1", "spend": 5, "max_budget": 10}]}})
        self.assertEqual(money(out), {"Key": "$1.00 of $4.00", "Personal": "$2.00 of $8.00", "Team": "$5.00 of $10.00"})
        self.assertEqual(times(out)["Key"][0], at(2026, 2))  # A time without a zone is UTC.

    def test_member_budget_replaces_a_missing_personal_budget(self):
        replies = {
            "key/info": {"info": {"user_id": "u", "team_id": "t"}},
            "user/info?user_id=u": {"user_info": {"spend": 140, "max_budget": None},
                                    "teams": [{"team_id": "t", "spend": 1200, "max_budget": 5000,
                                               "team_memberships": [{"user_id": "u", "spend": None}]}]},
            "team/info?team_id=t": {"team_info": {"team_member_budget_table": {"max_budget": 250}},
                                    "team_memberships": [{"user_id": "other", "spend": 3}, {"user_id": "u", "spend": 96}]}}
        self.assertEqual(money(self.check(replies)), {
            "Key": "$0.00 used", "Team member": "$96.00 of $250.00", "Team": "$1,200.00 of $5,000.00"})
        self.assertEqual(money(self.check({**replies, "team/info?team_id=t": 403}))["Personal"], "$140.00 used")

    def test_only_a_refused_key_falls_back_to_the_spend_report(self):
        today = datetime.now(timezone.utc).date()
        path = f"/user/spend/report?start_date={today.replace(day=1)}&end_date={today}"
        out = self.check({"key/info": 403, path: [{"total_cost": 1.25}, {"total_cost": 2.5}]})
        self.assertEqual(money(out), {"Month": "$3.75 spent by this user"})
        with self.assertRaisesRegex(LimitError, "error 500"):
            self.check({"key/info": 500, path: [{"total_cost": 1}]})


class Gateways(unittest.TestCase):
    def test_llmproxy_summary_wins_over_provider_sums(self):
        groups = {"g": {"remaining_percent": 30, "reset_time": "2100-01-02T00:00:00Z"},
                  "h": {"remaining_percent": 80, "reset_time": "2100-01-01T00:00:00Z"}}
        out = check(llmproxy, {"gw.example.com/v1/quota-stats": {
            "providers": {"a": {"total_requests": 3, "approx_cost": 0, "quota_groups": groups,
                                "tokens": {"input_cached": 1, "input_uncached": 2, "output": 4}}},
            "summary": {"total_requests": 5}}}, LLMPROXY_API_KEY="k", LLMPROXY_URL="https://gw.example.com")
        self.assertEqual(money(out), {"Lowest upstream quota": None, "Requests": "5 requests", "Tokens": "7 tokens"})
        # The reset is that of the lowest quota, not of the one that resets first.
        self.assertEqual((left(out)["Lowest upstream quota"], times(out)["Lowest upstream quota"][0]), (0.3, at(2100, 1, 2)))

    def test_bifrost_does_not_count_the_merged_rate_limit_twice(self):
        rate = {"token_max_limit": 100, "token_current_usage": 10, "token_reset_duration": "1h",
                "token_last_reset": "2026-01-09T23:30:00Z"}
        budget = {"max_limit": 10, "current_usage": 6, "reset_duration": "1M", "override_amount": 2, "override_mode": "forever"}
        with mock.patch.object(bifrost, "time", return_value=NOW):
            out = bifrost.parse({"budgets": [budget], "rate_limits": [rate], "rate_limit": rate,
                                 "provider_configs": [{"provider": "openai", "rate_limit": rate}]})
        self.assertEqual(money(out), {"Month": "$6.00 of $12.00", "Tokens": "10 of 100 tokens",
                                      "openai, Tokens": "10 of 100 tokens"})
        self.assertEqual(times(out)["Tokens"], (NOW + 1800, 3600))
        self.assertEqual(times(out)["Month"][0], None)
        self.assertRaises(LimitError, bifrost.parse, {})

    def test_sub2api(self):
        rates = [{"window": "5h", "used": 1, "limit": 4}, {"window": "7D", "used": 1, "limit": 2}]
        out = check(sub2api, {"gw.example.com/v1/usage?days=30&timezone=UTC": {
            "quota": {"used": 2, "limit": 10, "remaining": 8}, "balance": 3, "rate_limits": rates}},
            SUB2API_API_KEY="k", SUB2API_URL="https://gw.example.com/v1/usage")
        self.assertEqual(money(out), {"Key quota": "$2.00 of $10.00", "Rate limit, 5 hours": "$1.00 of $4.00",
                                      "Rate limit, Week": "$1.00 of $2.00", "Balance": "$3.00 left"})
        self.assertRaises(SignInAgain, sub2api.parse, {"isValid": False})

    def test_sub2api_subscription_replaces_the_key_quota(self):
        out = sub2api.parse({"planName": "Team", "quota": {"used": 2, "limit": 10, "remaining": 8},
                             "subscription": {"daily_usage_usd": 1, "daily_limit_usd": 4, "weekly_limit_usd": 9}})
        self.assertEqual((money(out), out["plan"]), ({"Day": "$1.00 of $4.00"}, "Team"))

    def test_zenmux(self):
        quota = {"usage_percentage": 0.25, "used_flows": 25, "max_flows": 100}
        plan = {"success": True, "data": {"plan": {"tier": "ultra"}, "quota_5_hour": quota, "quota_7_day": quota}}
        payg = {"success": True, "data": {"currency": "usd", "total_credits": 7}}
        out = check(zenmux, {"subscription/detail": plan, "payg/balance": payg}, ZENMUX_MANAGEMENT_API_KEY="k")
        self.assertEqual((left(out)["Week"], money(out)["Balance"], out["plan"]), (0.75, "$7.00 left", "Ultra"))
        out = check(zenmux, {"subscription/detail": plan, "payg/balance": 403}, ZENMUX_MANAGEMENT_API_KEY="k")
        self.assertEqual(list(left(out)), ["5 hours", "Week"])

    def test_clawrouter_micros_and_december_reset(self):
        summary = {"requestCount": 3, "totalTokens": 40, "actualCostMicros": 1_500_000}
        budget = {"spentMicros": 2_000_000, "limitMicros": 8_000_000, "windowKey": "m:2026-12"}
        out = check(clawrouter, {"clawrouter.openclaw.ai/v1/usage": {"budget": budget, "usage": {"summary": summary}}},
                    CLAWROUTER_API_KEY="k")
        self.assertEqual((money(out)["Month"], times(out)["Month"][0]), ("$2.00 of $8.00", at(2027, 1)))
        out = clawrouter.parse({"budget": {}, "usage": {"summary": summary}})
        self.assertEqual(money(out)["Month"], "$1.50 spent")


if __name__ == "__main__":
    unittest.main()
