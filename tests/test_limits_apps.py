import json
import unittest
from unittest import mock
from urllib.parse import urlsplit

from limits import abacus, chatbox, hark, langdock, manus, notion, t3chat, zoommate
from limits.common import LimitError, RateLimited, SignInAgain
from tests.provider import check, left, money, provider, times

NOW = 1_800_000_000


class Apps(unittest.TestCase):
    def test_abacus(self):
        points = {"success": True, "result": {"totalComputePoints": 200, "computePointsLeft": 150}}
        billing = {"success": True, "result": {"nextBillingDate": "2026-03-31T00:00:00Z", "currentTier": "Pro"}}
        replies = {"_getOrganizationComputePoints": points, "_getBillingInfo": billing}
        with provider(replies) as asked:
            got, = abacus.fetch("Cookie: a=b")
        self.assertEqual([(ask.get_header("Cookie"), ask.get_method()) for ask in asked], [("a=b", "GET"), ("a=b", "POST")])
        self.assertEqual((left(got), money(got), got["plan"]), ({"Credits": .75}, {"Credits": "50 of 200 credits"}, "Pro"))
        self.assertEqual(times(got)["Credits"], (1774915200, 31 * 86400))  # Since 28 February.
        for billing in (500, {"success": False, "error": "down"}):  # The points stand without it.
            got = check(abacus, {**replies, "_getBillingInfo": billing}, ABACUS_COOKIE="a=b")
            self.assertEqual((left(got), times(got)), ({"Credits": .75}, {"Credits": (None, None)}))

    def test_abacus_signed_out(self):
        for text, error in (("Session expired", SignInAgain), ("Try later", LimitError)):
            with self.assertRaises(LimitError) as caught:
                check(abacus, {"_getOrganizationComputePoints": {"success": False, "error": text}}, ABACUS_COOKIE="a=b")
            self.assertIs(type(caught.exception), error)

    def test_chatbox_pools(self):
        data = {"unified_token_usage": 60, "unified_token_limit": 200, "token_next_refresh_time": "2999-01-01T00:00:00Z",
                "expansion_pack_usage": 1, "expansion_pack_limit": 4, "image_used_count": 0, "image_total_quota": 0,
                "unified_token_usage_details": [
                    {"type": "plan", "token_usage": 25, "token_limit": 100},
                    {"type": "reward", "token_usage": 2, "token_limit": 10},
                    {"type": "gift", "token_usage": 2, "token_limit": 10},
                    {"type": "reward", "token_usage": 1, "token_limit": 50, "expires_at": "2020-01-01T00:00:00Z"}]}

        def ask(**more):
            return check(chatbox, {"/realtime": {"data": {**data, **more}}}, CHATBOX_LICENSE_KEY="k")

        got = ask()
        self.assertEqual(left(got), {"Plan": .75, "Credits": .8, "Top-up credits": .75})  # The total repeats the plan.
        self.assertEqual((times(got)["Plan"][0], times(got)["Top-up credits"][0]), (32472144000, None))
        self.assertEqual(left(ask(aggregated_reward_details={"token_usage": 1, "token_limit": 2}))["Credits"], .5)
        # The license ends before the next refill.
        self.assertEqual(times(ask(token_expire_time="2998-01-01T00:00:00Z"))["Plan"][0], None)
        for ended in ({"status": "expired"}, {"token_expire_time": "2020-01-01T00:00:00Z"}):
            self.assertEqual(money(ask(**ended))["Plan"], "Not active")
        self.assertEqual(left(ask(unified_token_usage_details=None)), {"Quota": .7, "Top-up credits": .75})

    def test_hark(self):
        # The free plan is from a captured reply in token-monitor's harkLimits.test.js.
        summary = {"plan": {"id": "free", "name": "Hark Pro", "unlimited": False}, "meters": {
            "harkTokens": {"dailyUsed": 800000, "dailyLimit": 8000000, "dailyResetsAt": "2026-11-10T09:31:57Z",
                           "poolUsed": 10000000, "poolLimit": 40000000, "poolResetsAt": "2026-12-09T09:28:49Z"},
            "perFeature": [
                {"feature": "message", "period": "day", "countUsed": 1, "countLimit": 4, "harkUsed": 1, "harkLimit": 10},
                {"feature": "message", "period": "week", "countUsed": 1, "countLimit": 4},
                {"feature": "x", "meter": "instances", "period": "day", "countUsed": 1, "countLimit": 1}]},
            "autoTopup": {"enabled": True, "spentThisPeriodMinor": 250}}
        for pasted in ("Cookie: a=1; __Secure-hark.session_token=abc.d%3D", "abc.d%3D"):
            with provider({"/billing/summary": summary}) as asked:
                got, = hark.fetch(pasted)
            self.assertEqual(asked[0].get_header("Cookie"), "__Secure-hark.session_token=abc.d%3D")
        self.assertEqual(left(got), {"Day": .9, "Month": .75, "Messages a day": .75, "Messages a day, tokens": .9,
                                     "Top-up": None})
        self.assertEqual((money(got)["Top-up"], got["plan"], times(got)["Day"]), ("$2.50 used", "Hark Pro", (1794303117, 86400)))
        summary["plan"] = {"id": "scale", "name": "hark pro³", "unlimited": True}
        got = check(hark, {"/billing/summary": summary}, HARK_COOKIE="a.b")
        self.assertEqual((money(got)["Tokens"], got["plan"]), ("Unlimited", "Hark Pro 3"))

    def test_hark_bare_token_may_end_in_an_equals_sign(self):
        with provider({}) as asked, self.assertRaises(LimitError):
            hark.fetch("abc.d+/=")
        self.assertEqual(asked[0].get_header("Cookie"), "__Secure-hark.session_token=abc.d+/=")
        for pasted in ("other=abc", "a=1; b=2"):
            with provider({}) as asked, self.assertRaises(SignInAgain):
                hark.fetch(pasted)
            self.assertEqual(asked, [])

    def test_langdock(self):
        plan = {"sessionUsageLimitsEnabled": True, "sessionUsagePercent": 12.5, "weeklyUsagePercent": 104.2,
                "sessionResetsAt": "2026-09-25T12:00:00.123Z"}
        reply = [{"result": {"data": {"json": {"planUsage": plan}}}}]

        def ask():
            with mock.patch.object(langdock, "request", return_value=reply):
                return langdock.fetch("a=1")[0]

        self.assertEqual(left(ask()), {"5 hours": .875, "Week": 0})
        plan["sessionUsageLimitsEnabled"] = False
        self.assertEqual(left(ask()), {"Week": 0})
        reply[0]["result"]["data"]["json"]["hasIncludedUsageLimits"] = False
        self.assertEqual(money(ask()), {"Usage": "No included usage limits"})
        for code, error in (("UNAUTHORIZED", SignInAgain), ("TOO_MANY_REQUESTS", RateLimited), ("FORBIDDEN", LimitError)):
            reply[0] = {"error": {"json": {"data": {"code": code}}}}
            with self.assertRaises(error):
                ask()

    def test_manus(self):
        reply = {"totalCredits": "1200", "periodicCredits": "300", "proMonthlyCredits": 1000, "refreshCredits": 25,
                 "maxRefreshCredits": 100, "nextRefreshTime": 0, "refreshInterval": "DAILY"}
        with provider({"/GetAvailableCredits": reply}) as asked:
            got, = manus.fetch("other=1; session_id=synthetic")
        self.assertEqual(asked[0].get_header("Authorization"), "Bearer synthetic")
        self.assertEqual(left(got), {"Balance": None, "Month": .3, "Daily": .25})
        self.assertEqual(times(got)["Daily"], (978307200, 86400))
        got = manus.read({"data": {"totalCredits": "bad", "refreshCredits": 300, "maxRefreshCredits": 100,
                                   "nextRefreshTime": "2026-11-10T00:00:00Z"}})
        self.assertEqual((money(got), times(got)["Refresh"]),
                         ({"Balance": "0 credits left", "Refresh": "0 of 100 credits"}, (1794268800, None)))
        with self.assertRaises(LimitError):
            manus.read({"data": {"renamed": 1}})
        with provider({}) as asked, self.assertRaises(SignInAgain):
            manus.fetch("other=1")
        self.assertEqual(asked, [])

    def test_t3chat_json_lines(self):
        body = '{"json":{"0":[[0],[null,0,0]]}}\n\n' + json.dumps({"json": [2, 0, [[{
            "subTier": "pro", "subscription": {"productName": "pro-plus", "currentPeriodEnd": 1780763009000},
            "usageFourHourPercentage": 12.5, "usageMonthPercentage": 34.25, "usagePeriodPercentage": 44,
            "usageFourHourNextResetAt": 1779366216000}]]]}) + "\n"
        with mock.patch.object(t3chat, "INPUT", "x"):
            got = check(t3chat, {"&input=x": body}, T3CHAT_COOKIE="a=1")
        self.assertEqual((left(got), got["plan"]), ({"4 hours": .875, "Month": .6575}, "Pro Plus"))
        self.assertEqual(times(got), {"4 hours": (1779366216, 14400), "Month": (1780763009, None)})

    def test_t3chat_fallbacks(self):
        got = t3chat.read([json.dumps({"usageFourHourPercentage": 5, "usageMonthPercentage": None, "usagePeriodPercentage": 65,
                                       "usageFourHourNextResetAt": -1, "usageWindowNextResetAt": NOW})])
        self.assertEqual((left(got), times(got)["4 hours"][0]), ({"4 hours": .95, "Month": .35}, NOW))
        with self.assertRaises(LimitError):
            t3chat.read(['{"json": {}}'])

    def test_zoommate_cookie_stays_on_its_own_host(self):
        login = {"data": {"nak": "Bearer synthetic", "user_profile": {"email": "person@example.com"}}}
        status = {"budget_cap": 1000, "used_credit": 250, "cycle_start_date": (NOW - 86400) * 1000, "cycle_end_date": NOW * 1000}
        replies = {"zoom.us%2F": login, "credits/status": {"data": {"credit_status": status}}}
        with provider(replies) as asked:
            got, = zoommate.fetch("a=1")
        self.assertEqual({urlsplit(ask.full_url).hostname for ask in asked}, {"zoommate.zoom.us"})
        self.assertEqual(asked[1].get_header("Authorization"), "Bearer synthetic")
        self.assertEqual((left(got), times(got), got["account"]),
                         ({"Credits": .75}, {"Credits": (NOW, 86400)}, "person@example.com"))
        status["is_unlimited"] = True
        self.assertEqual(money(check(zoommate, replies, ZOOMMATE_COOKIE="a=1")), {"Credits": "Unlimited"})


class Notion(unittest.TestCase):
    SPACES = {"u1": {"notion_user": {"u1": {"value": {"value": {"id": "u1", "email": "person@example.com"}}}}, "space": {
        "a-1": {"value": {"value": {"id": "a-1", "subscription_tier": "free"}}},
        "b-1": {"value": {"value": {"id": "b-1", "subscription_tier": "business"}}}}}}
    # The shape of CodexBar's captured reply, where the older limit's status does not cover these allowances.
    USAGE = {"status": "not_applicable", "allowances": [
        {"bucketId": "standard", "cadence": "billing_period", "state": "not_exposed"},
        {"bucketId": "auto", "cadence": "billing_period", "state": "resolved", "used": 8.98, "limit": 100,
         "periodStartMs": 1793196000000, "periodEndMs": 1795874400000, "credits": {"used": 134.66869, "limit": 1500}},
        {"bucketId": "flex", "cadence": "billing_period", "state": "resolved", "used": 20, "limit": 100}]}

    def ask(self, usage, premium=500, **settings):
        replies = {"/getSpaces": self.SPACES, "/getCreditRateLimitStatus": usage, "/getAIUsageEligibilityV2": premium}
        return check(notion, replies, NOTION_COOKIE="synthetic", **settings)

    def test_allowances(self):
        got = self.ask(self.USAGE)
        self.assertEqual(left(got), {"Standard": .9102, "Select": .8})
        self.assertEqual(money(got), {"Standard": "134.70 of 1,500 credits", "Select": None})
        self.assertEqual((got["account"], got["plan"]), ("person@example.com", "Business"))
        self.assertEqual(times(got)["Standard"], (1795874400, 2678400))
        got = self.ask(self.USAGE, {"premiumCredits": {"totalCreditBalance": 1200}})
        self.assertEqual(money(got)["Notion Credits"], "1,200 credits left")

    def test_chosen_workspace(self):
        self.assertEqual(self.ask(self.USAGE, NOTION_WORKSPACE_ID="A1")["plan"], "Free")

    def test_one_space_without_a_user_record(self):
        spaces = {"user": {"space": {"space": {"value": {"value": {"id": "space"}}}}}}
        self.assertEqual(notion.choose(spaces, "")[1]["id"], "space")

    def test_older_windows(self):
        usage = {"status": "within_limit", "resetsInSeconds": 12600, "window": {"window": "6h", "used": 42.5, "limit": 100},
                 "billingPeriodWindow": {"used": 18, "limit": 100, "periodEndMs": 1788000000000}}
        with mock.patch.object(notion, "time", return_value=NOW):
            got = self.ask(usage)
        self.assertEqual(left(got), {"6 hours": .575, "Month": .82})
        self.assertEqual(times(got), {"6 hours": (NOW + 12600, 21600), "Month": (1788000000, None)})
        with self.assertRaises(LimitError):
            self.ask({**usage, "status": "not_applicable"})


if __name__ == "__main__":
    unittest.main()
