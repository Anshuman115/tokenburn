import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from limits import (
    abliteration,
    aiand,
    aixy,
    atlascloud,
    devpass,
    futureagi,
    helmcode,
    hyper,
    lithosai,
    morse,
    munito,
    newapi,
    nous,
    sailresearch,
    tinyapi,
    trustedrouter,
    typesafe,
    wayfinder,
)
from limits.common import LimitError, SignInAgain
from tests.provider import check, left, money, provider, times

NOW = 1_796_000_000


class Gateways(unittest.TestCase):
    def test_abliteration_hyper_atlascloud(self):
        got = check(abliteration, {"/credits": {"data": {"total_credits": 10, "total_usage": 4}}}, ABLITERATION_API_KEY="k")
        self.assertEqual((left(got), money(got)), ({"Credits": .6}, {"Credits": "$4.00 of $10.00"}))
        got = check(hyper, {"/credits": {"balance": 1200.128}}, HYPER_API_KEY="k")
        self.assertEqual(money(got), {"Hypercredits": "1,200.13 HC left"})
        reply = {"object": "balance", "scope": "account", "available": {"currency": "usd", "value": "-1.5"}}
        self.assertEqual(money(check(atlascloud, {"/balance": reply}, ATLASCLOUD_API_KEY="k")), {"Balance": "-$1.50 left"})
        with self.assertRaises(LimitError):
            check(atlascloud, {"/balance": {**reply, "scope": "project"}}, ATLASCLOUD_API_KEY="k")

    def test_aiand_pages_and_counts_one_currency_exactly(self):
        pages = [{"data": [{"cost": "0.10000000", "currency": "jpy"}, {"cost": "100", "currency": "usd"},
                           {"cost": None, "currency": "jpy"}], "has_more": True, "next_after": "t", "next_after_id": "i"},
                 {"data": [{"cost": "0.2", "currency": "JPY"}], "has_more": True, "next_after": None}]
        with mock.patch.object(aiand, "request", side_effect=pages) as ask:
            got, = aiand.fetch("k")
        self.assertEqual(parse_qs(urlsplit(ask.call_args.args[0]).query),
                         {"range": ["30days"], "limit": ["100"], "after": ["t"], "after_id": ["i"]})
        self.assertEqual(money(got), {"Last 30 days (partial)": "0.30 JPY used"})
        with mock.patch.object(aiand, "request", return_value={"data": [], "has_more": False}):
            self.assertEqual(money(aiand.fetch("k")[0]), {"Last 30 days": "No spend"})

    def test_aixy_budgets(self):
        budget = {"scope": "api_key", "interval": "monthly", "shared": False, "limit_usd": "10",
                  "starts_at": "2026-11-01T00:00:00Z", "resets_at": "2026-12-01T00:00:00Z"}
        hard = {**budget, "enforcement": "hard", "availability":
                {"status": "available", "spent_usd": "2", "reserved_usd": "1", "remaining_usd": "7"}}
        monitor = {**budget, "scope": "team", "shared": True, "enforcement": "monitor", "spend_status": "available",
                   "spend_usd": "5", "remaining_usd": "5", "availability": {"status": "not_enforced"}}
        unknown = {**hard, "scope": "user", "availability": {"status": "unavailable"}}
        reply = {"object": "key.usage", "currency": "USD", "key": {"id": "k"}, "budgets": [hard, monitor, unknown],
                 "usage": {"window": "7d", "spend_usd": "3"}}
        got = check(aixy, {"https://own.example/v1/usage": reply}, AIXY_API_KEY="k", AIXY_BASE_URL="https://own.example/v1/")
        self.assertEqual(left(got), {"Key monthly": .7, "Team monthly, shared, warning only": .5, "User monthly": None,
                                     "Last 7 days, this key": None})
        self.assertEqual((money(got)["Key monthly"], money(got)["User monthly"]), ("$3.00 of $10.00", "Unavailable"))
        self.assertEqual(times(got)["Key monthly"], (1796083200, 30 * 86400))

    def test_devpass(self):
        plan = {"devPlan": "pro", "devPlanCreditsUsed": "5", "devPlanCreditsLimit": "20", "devPlanPremiumCreditsUsed": "1",
                "devPlanPremiumWeeklyLimit": "4", "devPlanPremiumWeekResetsAt": "2026-01-05T00:00:00.000Z",
                "usage": "31.42", "limit": "50"}
        got = check(devpass, {"/key": {"data": plan}}, DEVPASS_API_KEY="k")
        self.assertEqual(left(got), {"Billing cycle": .75, "Premium week": .75, "API key, all time": .3716})
        self.assertEqual(times(got)["Premium week"], (1767571200, 604800))
        got = check(devpass, {"/key": {"data": {"devPlan": "none", "usage": "31.42", "limit": None}}}, DEVPASS_API_KEY="k")
        self.assertEqual((money(got), got["plan"]), ({"API key, all time": "$31.42 used"}, "Pay as you go"))

    def test_futureagi_dates_are_utc(self):
        meter = {"display_name": "AI credits", "display_unit": "credits", "current_usage": 500, "free_allowance": 2000}
        reply = {"status": True, "result": {"billing_period_start": "2026-10-01", "billing_period_end": "2026-11-01",
                                            "total_estimated_cost": 1.25, "dimensions": [meter]}}
        with provider({"/usage-overview/": reply}, FI_API_KEY="a", FI_SECRET_KEY="b") as asked:
            got, = futureagi.fetch("a")
        self.assertEqual((asked[0].get_header("X-api-key"), asked[0].get_header("X-secret-key")), ("a", "b"))
        self.assertEqual((left(got)["AI credits"], times(got)["AI credits"]), (.75, (1793491200, 31 * 86400)))
        self.assertEqual(money(got)["Estimated cost"], "$1.25 used")
        with provider({}, FI_API_KEY="a"):
            self.assertFalse(futureagi.SOURCES[0].found())

    def test_helmcode_credits(self):
        reply = {"enabled": True, "periodStart": "2026-11-06T16:01:55Z", "periodEnd": "2026-12-06T16:01:55Z",
                 "allowanceCredits": 7000, "usedCredits": 10.6, "packCredits": 25, "frozen": False}
        got = check(helmcode, {"cloud-api.helmcode.com/api/usage/credits": reply}, HELMCODE_COOKIE="a=1")
        self.assertEqual(money(got), {"Credits": "10.60 of 7,000 credits", "Top-up credits": "25 credits left"})
        self.assertEqual(times(got)["Credits"], (1796572915, 30 * 86400))
        got = check(helmcode, {"/usage/credits": {**reply, "frozen": True}}, HELMCODE_COOKIE="a=1")
        self.assertIn("Credits, paused", money(got))

    def test_helmcode_without_a_credit_plan_falls_back_to_token_caps(self):
        quota = {"periodStart": "2026-12-01", "models": [
            {"model": "a", "cap": 100, "tokensUsed": 40}, {"model": "off", "cap": 0, "tokensUsed": 1},
            {"model": "short", "cap": 10, "tokensUsed": 1, "windowHours": 4, "periodEnd": "2026-12-04T19:25:48Z"}]}
        replies = {"/api/usage/quota": quota, "/api/billing": {"subscription": {"premium": False}},
                   "/api/billing/credits": {"balanceMicros": 12_500_000, "currency": "eur"}}
        got = check(helmcode, replies, HELMCODE_COOKIE="a=1")
        self.assertEqual(money(got), {"a": "40 of 100 tokens", "Prepaid balance": "12.50 EUR left"})
        self.assertEqual(times(got)["a"], (1798761600, None))
        replies["/api/billing"]["subscription"]["premium"] = True
        got = check(helmcode, replies, HELMCODE_COOKIE="a=1")
        self.assertEqual(times(got)["short"], (1796412348, 4 * 3600))

    def test_helmcode_cookie_goes_to_one_tenant(self):
        with provider({}, HELMCODE_TENANT="nanBuilders") as asked, self.assertRaises(LimitError):
            helmcode.fetch("a=1")
        self.assertEqual({urlsplit(ask.full_url).hostname for ask in asked}, {"cloud-api.nan.builders"})
        with provider({"/usage/credits": 500}) as asked, self.assertRaises(LimitError):
            helmcode.fetch("a=1")
        self.assertEqual(len(asked), 1)  # Only 404 means there is no credit plan.

    def test_lithosai_sends_the_csrf_cookie_back(self):
        cookie = "__Host-console_session=s; __Host-console_csrf=c"
        replies = {"/me": {"user": {"email": "dev@example.com"}, "activeOrganization": {"id": "org"}},
                   "/billing": {"balanceNanos": 3 * 10**9, "onHold": False}}
        with provider(replies) as asked:
            got, = lithosai.fetch(cookie)
        self.assertEqual((asked[-1].get_header("X-console-csrf"), asked[-1].get_header("X-organization-id")), ("c", "org"))
        # The spend report failed, and the balance stands.
        self.assertEqual((money(got), got["account"]), ({"Prepaid credits": "$3.00 left"}, "dev@example.com"))
        for bad in ({"id": "org\r\nX-Other: 1"}, {"id": ""}):
            with provider({**replies, "/me": {"user": {}, "activeOrganization": bad}}), self.assertRaises(LimitError):
                lithosai.fetch(cookie)
        with provider({}) as asked, self.assertRaises(LimitError):
            lithosai.fetch("__Host-console_session=s")
        self.assertEqual(asked, [])

    def test_lithosai_spend(self):
        def ask(url, *_):
            today = parse_qs(urlsplit(url).query)["end"][0]
            return {"days": [{"day": "2000-01-01", "nanos": 10**9}, {"day": today, "nanos": 5 * 10**8}]}

        replies = {"/me": {"user": {}, "activeOrganization": {"id": "org"}}, "/billing": {"balanceNanos": 0, "onHold": True}}
        with provider(replies), mock.patch.object(lithosai, "optional", ask):
            got, = lithosai.fetch("__Host-console_session=s; __Host-console_csrf=c")
        self.assertEqual(money(got), {"Prepaid credits, on hold": "$0.00 left", "Today (UTC)": "$0.50 used",
                                      "Month": "$1.50 used"})

    def test_morse_counts_microdollars(self):
        reply = {"account": {"balance_micros": 2_500_000}, "spend_limit": {
            "limit_micros": 5_000_000, "spent_micros": 1_250_000, "reset": "never", "resets_at": "2027-01-01T00:00:00Z"}}
        got = check(morse, {"/key": reply}, MORSE_API_KEY="k")
        self.assertEqual(money(got), {"Balance": "$2.50 left", "Key limit": "$1.25 of $5.00"})
        self.assertEqual((left(got)["Key limit"], times(got)["Key limit"]), (.75, (None, None)))

    def test_munito(self):
        reply = {"periods": [{"period": "day", "spent_usd": "8", "limit_usd": "8", "stopped_until": "2026-11-05T00:00:00Z"},
                             {"period": "month", "spent_usd": 3, "limit_usd": None}, {"period": "year", "spent_usd": 3}]}
        got = check(munito, {"/limits": reply}, MUNITO_API_KEY="k")
        self.assertEqual((left(got), money(got)["Month"]), ({"Day": 0, "Month": None}, "$3.00 used"))
        self.assertEqual(times(got)["Day"], (1793836800, 86400))

    def test_newapi_account(self):
        account = {"quota": 25_000_000, "used_quota": 5_000_000, "group": "vip"}
        replies = {"/api/status": {"data": {"quota_per_unit": 500_000}},
                   "https://relay.example/api/user/self": {"success": True, "data": account}}
        settings = {"NEWAPI_BASE_URL": "https://relay.example/v1/", "NEWAPI_ACCESS_TOKEN": "t", "NEWAPI_USER_ID": "42"}
        with provider(replies, **settings) as asked:
            got, = newapi.fetch()
        # The first request needs no login, and gets none.
        self.assertEqual([ask.get_header("Authorization") for ask in asked], [None, "Bearer t"])
        self.assertEqual(asked[1].get_header("New-api-user"), "42")
        self.assertEqual((money(got), got["plan"]), ({"Balance": "$50.00 left", "All time": "$10.00 used"}, "vip"))
        account["quota"] = -1
        self.assertEqual(money(check(newapi, replies, **settings))["Balance"], "Unlimited")

    def test_newapi_api_key(self):
        settings = {"NEWAPI_BASE_URL": "https://relay.example", "NEWAPI_API_KEY": "k"}
        reply = {"code": True, "data": {"total_available": 1_500_000, "total_used": 500_000}}
        got = check(newapi, {"/api/usage/token/": reply}, **settings)  # No status page, so the usual unit counts.
        self.assertEqual((left(got), money(got)), ({"Key quota": .75}, {"Key quota": "$1.00 of $4.00"}))
        with self.assertRaises(LimitError):
            check(newapi, {"/api/usage/token/": {"code": False, "message": "no"}}, **settings)
        with provider({}, NEWAPI_BASE_URL="http://relay.example", NEWAPI_API_KEY="k") as asked, self.assertRaises(LimitError):
            newapi.fetch()
        self.assertEqual(asked, [])

    def test_sail_counts_cents(self):
        reply = {"available": True, "has_metronome_customer": True, "balance_unavailable": False,
                 "balance": 12345.67, "period_spend": 1234, "effective_range": "30d"}
        self.assertEqual(money(check(sailresearch, {"?range=30d": reply}, SAIL_API_KEY="k")),
                         {"Balance": "$123.46 left", "Last 30 days": "$12.34 used"})

    def test_tinyapi(self):
        replies = {"/credits": {"success": True, "data": {"totalAvailable": 42.128}}}
        self.assertEqual(money(check(tinyapi, replies, TINYAPI_COOKIE="a=1")), {"Balance": "42.13 credits left"})
        replies["/credits"]["success"] = False
        with self.assertRaises(LimitError):
            check(tinyapi, replies, TINYAPI_COOKIE="a=1")

    def test_trustedrouter(self):
        # 1 dollar is held by a request in flight, so 4 remain although only 5 of 10 are spent.
        data = {"limit_microdollars": 10_000_000, "limit_remaining_microdollars": 4_000_000,
                "usage_daily_microdollars": 1_000_000, "usage_weekly_microdollars": 2_000_000,
                "usage_monthly_microdollars": 5_000_000}
        got = check(trustedrouter, {"/key": {"data": data}}, TRUSTEDROUTER_API_KEY="k")
        self.assertEqual(money(got), {"Key limit": "$6.00 of $10.00", "Today": "$1.00 used", "Week": "$2.00 used",
                                      "Month": "$5.00 used"})
        self.assertEqual(left(got)["Key limit"], .4)

    def test_typesafe_skips_used_up_credit(self):
        credit = {"amount": 5, "remaining": 4, "expiresAt": "2026-10-19T00:00:00Z"}
        billing = {"plan": "free_plan", "spent": 0.01, "balance": 4.98, "cycleLabel": "September 2026",
                   "credits": [credit, {**credit, "remaining": 0}]}
        got = check(typesafe, {"/billing/overview": {"billing": billing}}, TYPESAFE_COOKIE="a=1")
        self.assertEqual(left(got), {"Balance": None, "September 2026": None, "Credit until 19 Oct": .8})
        self.assertEqual((money(got)["Credit until 19 Oct"], got["plan"]), ("$1.00 of $5.00", "Free"))
        with self.assertRaises(SignInAgain):
            check(typesafe, {"/billing/overview": "<html><title>Log in</title></html>"}, TYPESAFE_COOKIE="a=1")

    def test_wayfinder_unpriced_is_not_dollars(self):
        reply = {"priced": True, "realized": 1, "saved": 2, "requests": 3, "saved_pct": 38.2}
        settings = {"WAYFINDER_GATEWAY_URL": "http://127.0.0.1:8088/"}
        self.assertEqual(money(check(wayfinder, {"127.0.0.1:8088/v1/savings?period=30d": reply}, **settings)),
                         {"Last 30 days": "$1.00 spent, $2.00 saved"})
        self.assertEqual(money(check(wayfinder, {"/v1/savings?period=30d": {**reply, "priced": False}}, **settings)),
                         {"Last 30 days": "3 requests, 38.2% saved"})


class Nous(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        clock = mock.patch.object(nous, "time", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def login(self, own=None, shared=None):
        """The token that would be sent, and where."""
        for path, state in ((self.home / "auth.json", own), (self.home / "shared/nous_auth.json", shared)):
            path.parent.mkdir(exist_ok=True)
            path.unlink(missing_ok=True)
            if state:
                path.write_text(json.dumps(state))
        with provider({"/api/oauth/account": {"purchased_credits_remaining": 1}}, HERMES_HOME=str(self.home)) as asked:
            nous.fetch()
        return asked[0].get_header("Authorization").removeprefix("Bearer "), urlsplit(asked[0].full_url).hostname

    @staticmethod
    def token(person, hours):
        claims = base64.urlsafe_b64encode(json.dumps({"sub": person, "exp": NOW + hours * 3600}).encode()).decode()
        return f"h.{claims.rstrip('=')}.s"

    def test_login_from_the_pool(self):
        self.assertEqual(self.login({"credential_pool": {"nous": [
            {"auth_type": "api_key", "access_token": "key", "expires_at": "2031-01-01T00:00:00Z"},
            {"auth_type": "oauth", "access_token": "older", "expires_at": "2029-01-01T00:00:00Z"},
            {"auth_type": "oauth", "access_token": "newer", "expires_at": "2030-01-01T00:00:00Z"}]}}),
            ("newer", "portal.nousresearch.com"))

    def test_token_goes_only_to_nous(self):
        for address, host in (("https://preview.nousresearch.com/", "preview.nousresearch.com"),
                              ("https://nousresearch.com.example.com", "portal.nousresearch.com"),
                              ("https://example.com@portal.nousresearch.com", "portal.nousresearch.com"),
                              ("https://notnousresearch.com", "portal.nousresearch.com"),
                              ("http://preview.nousresearch.com", "portal.nousresearch.com")):
            state = {"providers": {"nous": {"access_token": "t", "portal_base_url": address}}}
            self.assertEqual(self.login(state), ("t", host))

    def test_shared_login_is_used_only_for_the_same_person(self):
        old, new, other = self.token("one", -1), self.token("one", 1), self.token("two", 1)
        self.assertEqual(self.login({"providers": {"nous": {"access_token": old}}}, {"access_token": new})[0], new)
        self.assertEqual(self.login(None, {"access_token": other})[0], other)
        with self.assertRaises(SignInAgain):
            self.login({"providers": {"nous": {"access_token": old}}}, {"access_token": other})
        with self.assertRaises(SignInAgain):  # A guest login has no account.
            self.login({"providers": {"nous": {"auth_method": "anonymous"}}}, {"access_token": other})

    def test_credit_plan(self):
        got = nous.read({"user": {"email": "dev@example.com"},
                         "subscription": {"plan": "Ultra", "monthly_credits": "220", "credits_remaining": None,
                                          "rollover_credits": 3},
                         "purchased_credits_remaining": 19.25,
                         "paid_service_access": {"subscription_credits_remaining": 55}})
        self.assertEqual(left(got)["Subscription credits"], .25)
        self.assertEqual(money(got), {"Subscription credits": "$165.00 of $220.00", "Rollover credits": "$3.00 left",
                                      "Top-up credits": "$19.25 left"})

    def test_more_credits_than_the_grant_is_not_a_share(self):
        got = nous.read({"subscription": {"monthly_credits": 20, "credits_remaining": 25}})
        self.assertEqual((left(got), money(got)), ({"Subscription credits": None}, {"Subscription credits": "$25.00 left"}))
        self.assertEqual(money(nous.read({"subscription": {"monthly_credits": 20}})), {"Subscription credits": "$20.00 a month"})

    def test_gauges_drop_bad_entries_and_hide_zero_grant(self):
        day = {"id": "day", "scope": "all", "used_bp": 3915, "resets_at_ms": 1796267319000}
        got = nous.read({"subscription": {"monthly_credits": 0, "credits_remaining": 0}, "usage_window": {"gauges": [
            day, {**day, "used_bp": 9000}, {"id": "week", "scope": "other", "used_bp": 1},
            {"id": "month", "scope": "all", "used_bp": 10001},
            {"id": "sprint", "label": "Sprint", "scope": "all", "used_bp": 0, "resets_at_ms": (NOW + 400 * 86400) * 1000}]}})
        self.assertEqual(left(got), {"Day": .6085, "Sprint": 1})
        self.assertEqual(times(got), {"Day": (1796267319, 86400), "Sprint": (None, None)})
        with self.assertRaises(LimitError):  # A limit on the large models alone is not the plan's limit.
            nous.read({"usage_window": {"gauges": [{"id": "top_tier", "scope": "top_tier", "used_bp": 100}]}})


if __name__ == "__main__":
    unittest.main()
