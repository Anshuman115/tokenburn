"""Limit checks of the Asian providers. The replies are cut down from the tests of the projects named in each module."""
import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from limits import (
    alibaba,
    deepseek,
    kimi,
    longcat,
    mimo,
    minimax,
    moonshot,
    qoder,
    qwencloud,
    sakana,
    siliconflow,
    stepfun,
    trae,
    volcengine,
    workbuddy,
    zai,
    zcode,
)
from limits.common import LimitError, RateLimited, SignInAgain
from tests.provider import check, left, money, provider, times

NOW = int(time.time())


def ask(module, id, replies, **settings):
    """(reports, requests) of one source of a module that has several."""
    source = next(source for source in module.SOURCES if source.id == id)
    with provider(replies, **settings) as asked:
        assert source.found()
        return source.fetch(), asked


class Kimi(unittest.TestCase):
    def test_a_ratio_wins_over_counts_with_no_matching_reset(self):
        out = kimi.parse({"usage": {"limit": "100", "remaining": "75", "resetTime": "2026-01-09T00:00:00Z"},
                          "limits": [{"window": {"duration": 300, "timeUnit": "TIME_UNIT_MINUTE"},
                                      "detail": {"limit": "200", "used": "50"}}],
                          "usages": {"limit_5h": {"used_ratio": 0.1}, "limit_7d": {"used_ratio": -0.5},
                                     "limit_month_total": {"used_ratio": 0.4}, "limit_month_code": {"used_ratio": 0.3}},
                          "user": {"membership": {"level": "LEVEL_INTERMEDIATE"}}})
        self.assertEqual(left(out), {"5 hours": 0.9, "Week": 0.75, "Month": 0.6})
        self.assertEqual(out["plan"], "Allegretto")

    def test_counts_of_the_same_period_correct_a_ratio_of_zero(self):
        out = kimi.parse({"limits": [{"window": {"duration": 300, "timeUnit": "TIME_UNIT_MINUTE"},
                                      "detail": {"limit": "100", "used": "100", "resetTime": "2026-10-06T13:23:46.915474Z"}}],
                          "usages": {"limit_5h": {"used_ratio": 0, "reset_time": "2026-10-06T13:23:46Z"}}})
        self.assertEqual(left(out), {"5 hours": 0})

    def test_no_limits_is_not_an_unused_plan(self):
        for reply in ({}, {"usages": {"limit_5h": {}}}, {"usage": {"limit": "100", "remaining": "120"}}):
            self.assertRaises(LimitError, kimi.parse, reply)

    def test_an_expired_cli_login_is_not_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kimi-code.json"
            path.write_text(json.dumps({"access_token": "x", "expires_at": NOW - 5}))
            with patch.object(kimi, "credential_files", lambda: [path]), provider({}) as asked:
                self.assertRaises(SignInAgain, kimi.from_cli)
            self.assertEqual(asked, [])


class ZaiAndZcode(unittest.TestCase):
    def test_windows_and_plan(self):
        out = check_zai({"data": {"planName": "GLM Coding Pro", "limits": [
            {"type": "TIME_LIMIT", "unit": 5, "number": 1, "usage": 100, "remaining": 90, "percentage": 10},
            {"type": "TOKENS_LIMIT", "unit": 6, "number": 1, "percentage": 40},
            {"type": "TOKENS_LIMIT", "unit": 3, "number": 5, "usage": 1000, "currentValue": 300, "remaining": 800}]}})
        self.assertEqual(left(out), {"5 hours": 0.7, "Week": 0.6, "MCP, month": 0.9})
        self.assertEqual(out["plan"], "GLM Coding Pro")

    def test_refused_key_and_missing_limits(self):
        self.assertRaises(SignInAgain, zai.parse, {"code": 401, "success": False})
        self.assertRaises(LimitError, zai.parse, {"success": True, "data": {"limits": []}})

    def test_impossible_five_hour_reset_is_dropped(self):
        limit = {"type": "TOKENS_LIMIT", "unit": 3, "number": 5, "percentage": 1, "nextResetTime": (NOW + 36000) * 1000}
        self.assertIsNone(zai.parse({"data": {"limits": [limit]}})["windows"][0]["resetsAt"])

    def test_china_account_without_a_plan_shows_its_balance(self):
        replies = {zai.QUOTA: {"success": False, "code": 500, "msg": "当前用户不存在coding plan"},
                   "query-customer-account-report": {"success": True, "data": {"availableBalance": 7}}}
        [out], asked = ask(zai, "zai", replies, ZAI_API_KEY="k", ZAI_REGION="china")
        self.assertEqual(money(out), {"Balance": "¥7.00 left"})
        self.assertEqual({r.host for r in asked}, {"open.bigmodel.cn", "www.bigmodel.cn"})

    def test_team_plan_names_its_organisation(self):
        replies = {"?type=2": {"data": {"limits": [{"type": "TOKENS_LIMIT", "unit": 6, "number": 1, "percentage": 40}]}}}
        [out], [asked] = ask(zai, "zai-team", replies, ZAI_TEAM_API_KEY="k", ZAI_TEAM_ORGANIZATION_ID="org",
                             ZAI_TEAM_PROJECT_ID="proj")
        self.assertEqual((asked.host, asked.get_header("Bigmodel-project")), ("open.bigmodel.cn", "proj"))
        self.assertEqual(left(out), {"Week": 0.6})

    def test_zcode_uses_its_saved_key_until_signed_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            entry = {"options": {"apiKey": "k"}}
            (data / "setting.json").write_text('{"providerFamilyDomain": "bigmodel"}')
            with patch.object(zcode, "data_folder", lambda: data):
                for more, works in (({}, True), ({"enabled": False}, False),
                                    ({"enabled": False, "systemDisabledReason": "quota"}, True)):
                    config = {"provider": {"builtin:bigmodel-coding-plan": {**entry, **more}}}
                    (data / "config.json").write_text(json.dumps(config))
                    if works:
                        self.assertEqual(zcode.saved_key(), ("https://open.bigmodel.cn", "k"))
                    else:
                        self.assertRaises(LimitError, zcode.saved_key)


def check_zai(reply):
    [out], _ = ask(zai, "zai", {zai.QUOTA: reply}, ZAI_API_KEY="k")
    return out


class Minimax(unittest.TestCase):
    ROW = {"model_name": "general", "current_interval_remaining_percent": 50}

    def test_a_refused_key_tries_the_older_address_and_then_china(self):
        old = "api.minimax.io/v1/api/openplatform/coding_plan/remains"
        self.assertEqual(left(check(minimax, {"/token_plan/remains": 401, old: {"model_remains": [self.ROW]}},
                                    MINIMAX_API_KEY="k")), {"5 hours": 0.5})
        refused = {"base_resp": {"status_code": 1004, "status_msg": "login fail"}}
        out = check(minimax, {"api.minimaxi.com/v1/token_plan/remains": {"model_remains": [self.ROW]},
                              "remains": refused}, MINIMAX_API_KEY="k")
        self.assertEqual(left(out), {"5 hours": 0.5})

    def test_a_chosen_region_is_the_only_one_asked(self):
        with provider({}, MINIMAX_API_KEY="k", MINIMAX_REGION="china") as asked:
            self.assertRaises(LimitError, minimax.SOURCES[0].fetch)
        self.assertEqual({r.host for r in asked}, {"api.minimaxi.com"})

    def test_a_pause_is_obeyed(self):
        with provider({"remains": 429}, MINIMAX_API_KEY="k") as asked:
            self.assertRaises(RateLimited, minimax.SOURCES[0].fetch)
        self.assertEqual(len(asked), 1)

    def test_percent_and_placeholder(self):
        out = minimax.parse({"data": {"current_subscribe_title": "Plus", "model_remains": [
            {"model_name": "general", "current_interval_remaining_percent": 80, "current_interval_status": 1,
             "end_time": 1_800_000_000_000, "current_weekly_remaining_percent": 100, "current_weekly_status": 3}]}})
        self.assertEqual((left(out), out["plan"]), ({"5 hours": 0.8}, "Plus"))
        self.assertEqual(out["windows"][0]["resetsAt"], 1_800_000_000)

    def test_usage_count_is_what_remains_and_may_be_text(self):
        out = minimax.parse({"model_remains": [{"current_interval_total_count": "1500", "current_interval_usage_count": "1200"}]})
        self.assertEqual(money(out), {"5 hours": "300 of 1,500 requests"})


class Alibaba(unittest.TestCase):
    def test_an_expired_plan_does_not_lend_its_counters(self):
        full = {"per5HourUsedQuota": 100, "per5HourTotalQuota": 100}
        some = {"per5HourUsedQuota": 25, "per5HourTotalQuota": 100, "perWeekUsedQuota": 10, "perWeekTotalQuota": 200}
        expired = {"status": "EXPIRED", "codingPlanQuotaInfo": full}
        active = {"planName": "Pro", "status": "VALID", "codingPlanQuotaInfo": some}
        out = alibaba.parse({"data": {"codingPlanInstanceInfos": [expired, active]}})
        self.assertEqual((left(out), out["plan"]), ({"5 hours": 0.75, "Week": 0.95}, "Pro"))
        self.assertRaises(LimitError, alibaba.parse, {"data": {"codingPlanInstanceInfos": [expired]}})
        self.assertRaises(LimitError, alibaba.parse, {"data": {"codingPlanInstanceInfos": [expired, {"status": "VALID"}]}})

    def test_counters_beside_the_plan(self):
        out = alibaba.parse({"data": {"codingPlanInstanceInfos": [{"planName": "Pro", "status": "VALID"}],
                                      "codingPlanQuotaInfo": {"per5HourUsedQuota": 52, "per5HourTotalQuota": 1000,
                                                              "per5HourQuotaNextRefreshTime": 1700000300000}}})
        self.assertEqual((left(out), times(out)), ({"5 hours": 0.948}, {"5 hours": (1700000300, 18000)}))


class QwenCloud(unittest.TestCase):
    def test_shares_in_nested_json_and_the_login_cookie_first(self):
        inner = json.dumps({"per5HourPercentage": 0.25, "per1MonthPercentage": "0.5"})
        replies = {"info.json": {"data": {"secToken": "t"}}, "_v=undefined": {"data": {"DataV2": {"data": inner}}}}
        [out], asked = ask(qwencloud, "qwencloud", replies, QWEN_CLOUD_COOKIE="Cookie: csrf=plain; login_aliyunid_csrf=login")
        self.assertEqual(left(out), {"5 hours": 0.75, "Month": 0.5})
        self.assertEqual(asked[1].get_header("X-csrf-token"), "login")

    def test_signed_out(self):
        self.assertRaises(SignInAgain, qwencloud.parse, {"code": "ConsoleNeedLogin"})


class Qoder(unittest.TestCase):
    MEMBER = {"total_quota": {"quota_summary": {"used_value": 25, "limit_value": 100}}, "nextResetAt": 1_800_000_000_000}

    def test_only_the_members_share_of_the_team_counts(self):
        shared = {"shared_quota": {"quota_summary": {"used_value": 1200, "limit_value": 5000}},
                  "organization_pool": {"used_value": 20000, "limit_value": 80000}}
        out = check(qoder, {"me/usages/big_model_credits": self.MEMBER, "organization-shared-usages/big_model_credits": shared},
                    QODER_COOKIE="a=b")
        self.assertEqual(left(out), {"Credits": 0.75, "Team credits": 0.76})
        self.assertEqual(times(out)["Credits"], (1_800_000_000, None))

    def test_a_seat_without_credits_shows_the_bought_package(self):
        none = {"total_quota": {"quota_summary": {"used_value": 0, "limit_value": 0}}}
        package = {"qoderUsage": {"refreshAt": 1_800_000_000_000,
                                  "orgResourcePackage": {"used": 1200, "remaining": 3800, "cap": 5000, "available": True}}}
        out = check(qoder, {"me/usages/big_model_credits": none, "sash/api/v2/me/usage": package}, QODER_COOKIE="a=b")
        self.assertEqual(money(out), {"Organization credits": "1,200 of 5,000 credits"})
        with provider({"me/usages/big_model_credits": none}, QODER_COOKIE="a=b"):
            self.assertRaises(LimitError, qoder.SOURCES[0].fetch)


class Volcengine(unittest.TestCase):
    CODING = {"Result": {"QuotaUsage": [{"Level": "session", "Percent": 12.5, "ResetTimestamp": 0},
                                        {"Level": "weekly", "Percent": 10, "ResetTimestamp": 1782662400}]}}
    KEYS = {"VOLCENGINE_ACCESS_KEY_ID": "a", "VOLCENGINE_SECRET_ACCESS_KEY": "s"}
    ASK_CODING, ASK_AGENT = "GetCodingPlanUsage&Version=2024-01-01", "GetAFPUsage&Version=2024-01-01"

    def test_signature(self):
        headers = volcengine.sign("GetCodingPlanUsage", "AKLTTEST", "synthetic-secret", "cn-beijing",
                                  datetime.fromtimestamp(1_781_654_400, timezone.utc))
        self.assertTrue(headers["Authorization"].endswith(
            "Signature=ed2060a8159cf467246072ae8c43105b7406220ed623ccd35f226c19e06afe5b"))

    def test_any_agent_plan_failure_keeps_the_coding_plan(self):
        for failure in (403, 500, {"ResponseMetadata": {"Error": {"Code": "InternalError"}}}):
            out = check(volcengine, {self.ASK_CODING: self.CODING, self.ASK_AGENT: failure}, **self.KEYS)
            self.assertEqual(times(out), {"5 hours": (None, 18000), "Week": (1782662400, 604800)})

    def test_agent_plan_alone(self):
        agent = {"Result": {"AFPFiveHour": {"Quota": 100, "Used": 40, "ResetTime": 1782226478000},
                            "AFPDaily": {"Quota": 9, "Used": 9}, "AFPWeekly": {"Quota": 0, "Used": 0}}}
        out = check(volcengine, {self.ASK_CODING: {"Result": {}}, self.ASK_AGENT: agent}, **self.KEYS)
        self.assertEqual((left(out), times(out)), ({"Agent, 5 hours": 0.6}, {"Agent, 5 hours": (1782226478, 18000)}))
        with provider({self.ASK_CODING: {"Result": {}}, self.ASK_AGENT: 500}, **self.KEYS), \
                self.assertRaisesRegex(LimitError, "error 500"):
            volcengine.SOURCES[0].fetch()


class Stepfun(unittest.TestCase):
    def test_rolling_windows(self):
        out = stepfun.parse({"status": 1, "five_hour_usage_left_rate": 0.9, "weekly_usage_left_rate": 0.5,
                             "five_hour_usage_reset_time": "1800000000", "weekly_usage_reset_time": "1800600000",
                             "subscription_credit_left_rate": 0.1})
        self.assertEqual(times(out), {"5 hours": (1800000000, 18000), "Week": (1800600000, 604800)})
        self.assertEqual(left(out), {"5 hours": 0.9, "Week": 0.5})

    def test_credit_plans(self):
        none = {"status": 1, "five_hour_usage_reset_time": "0", "weekly_usage_reset_time": "0"}
        for more, share in (
                ({"plan_credit_rate_limit": {"credit_buckets": [{"credit_total": 100, "credit_residual": 10},
                                                                {"credit_total": 300, "credit_residual": 290}]}}, 0.75),
                # A bucket that cannot be right gives way to the rate.
                ({"plan_credit_rate_limit": {"credit_buckets": [{"credit_total": 100, "credit_residual": 110}],
                                             "subscription_credit_left_rate": 0.4}}, 0.4),
                ({"plan_credit_rate_limit": {"subscription_credit_left_rate": None}, "subscription_credit_left_rate": 0.3}, 0.3)):
            self.assertEqual(left(stepfun.parse({**none, **more})), {"Credits": share})

    def test_the_international_site_is_its_own_app(self):
        replies = {"QueryStepPlanRateLimit": {"status": 1, "subscription_credit_left_rate": 0.3}}
        with provider(replies, STEPFUN_COOKIE="x=1; Oasis-Token=tok", STEPFUN_REGION="international") as asked:
            stepfun.SOURCES[0].fetch()
        self.assertEqual((asked[0].host, asked[0].get_header("Oasis-appid")), ("platform.stepfun.ai", "20700"))
        self.assertIn("Oasis-Token=tok;", asked[0].get_header("Cookie"))


class Trae(unittest.TestCase):
    def test_packs(self):
        def pack(quota, **usage):
            return {"entitlement_base_info": {"quota": quota}, "usage": usage}

        out = trae.parse_packs({"user_entitlement_pack_list": [
            pack({"credits_limit": 100}, credits_amount=20), pack({"solo": True}), pack({"credits_limit": 100})]})
        self.assertEqual(left(out), {"Credits": 0.9})
        self.assertRaises(LimitError, trae.parse_packs, {"user_entitlement_pack_list": [pack({"solo": True})]})
        self.assertRaises(LimitError, trae.parse_packs, {"user_entitlement_pack_list": [pack({}, credits_amount=1)]})

    def test_cookie_login_makes_a_short_token(self):
        replies = {"GetUserToken": {"Result": {"Token": "short"}},
                   "user_current_entitlement_list": {"is_credits_billing": True,
                                                     "usage_summary": {"total_amount": 10, "consumed_amount": 4}}}
        [out], asked = ask(trae, "trae-cn", replies, TRAE_CN_COOKIE="a=b")
        self.assertEqual(left(out), {"Credits": 0.6})
        self.assertEqual(asked[1].get_header("Authorization"), "Cloud-IDE-JWT short")

    def test_an_expired_session_is_found_in_the_first_reply(self):
        for reply in ({"code": 1001}, "<!doctype html>"):
            self.assertRaises(SignInAgain, ask, trae, "trae-cn", {"GetUserToken": reply}, TRAE_CN_COOKIE="a=b")


class WorkBuddy(unittest.TestCase):
    PERSONAL = {"code": 0, "data": {"Response": {"Data": {"Accounts": [
        {"Status": 0, "CycleCapacitySizePrecise": "500", "CycleCapacityRemainPrecise": "400"},
        {"Status": 3, "CycleCapacitySizePrecise": "900", "CycleCapacityRemainPrecise": "0"}]}}}}

    def token(self, replies, **settings):
        return ask(workbuddy, "workbuddy-token", replies, WORKBUDDY_ACCESS_TOKEN="t", **settings)

    def test_used_up_packages_do_not_count(self):
        [out], _ = self.token({"get-user-resource": self.PERSONAL})
        self.assertEqual(left(out), {"Credits": 0.8})

    def test_enterprise(self):
        for limit, text in ((200, "50 of 200 credits"), (-1, "50 credits used")):
            [out], [asked] = self.token({"get-enterprise-user-usage": {"data": {"limitNum": limit, "credit": 50}}},
                                        WORKBUDDY_ENTERPRISE_ID="e1")
            self.assertEqual(money(out), {"Credits": text})
            self.assertEqual(asked.get_header("X-enterprise-id"), "e1")

    def test_errors_inside_the_body(self):
        for code, error in ((401, SignInAgain), (429, RateLimited), (500, LimitError)):
            self.assertRaises(error, self.token, {"get-user-resource": {"code": code}})

    def test_the_international_site_falls_back_to_the_older_address(self):
        [out], asked = self.token({"/v2/billing/meter/get-user-resource": self.PERSONAL}, WORKBUDDY_REGION="international")
        self.assertEqual([r.selector for r in asked],
                         ["/billing/meter/get-user-resource", "/v2/billing/meter/get-user-resource"])
        self.assertEqual(left(out), {"Credits": 0.8})

    def test_a_signed_out_app_leaves_its_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(workbuddy, "app_support", lambda name: Path(tmp)):
            path = Path(tmp) / "Data/Public/auth/workbuddy-desktop.info"
            path.parent.mkdir(parents=True)
            path.write_text("{}")
            self.assertEqual(workbuddy.saved(), [(workbuddy.CHINA, path)])
            Path(f"{path}.logged-out").touch()
            self.assertEqual(workbuddy.saved(), [])


class Others(unittest.TestCase):
    def test_moonshot(self):
        out = check(moonshot, {"api.moonshot.cn/v1/users/me/balance": {
            "code": 0, "status": True, "data": {"available_balance": 12.5, "cash_balance": -1.0}}},
            MOONSHOT_API_KEY="k", MOONSHOT_REGION="china")
        self.assertEqual(money(out), {"Balance": "¥12.50 left, ¥1.00 owed"})

    def test_mimo_times_are_utc(self):
        out = mimo.parse({"quota": {"total_credits": 1000, "used_credits": 250},
                          "period": {"start_at": "2026-12-01 00:00:00", "end_at": "2027-01-01 00:00:00"}})
        self.assertEqual(left(out), {"Credits": 0.75})
        self.assertEqual(times(out), {"Credits": (datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp(), 31 * 86400)})
        self.assertRaises(LimitError, mimo.parse, {"quota": {"total_credits": 0, "used_credits": 0}})

    def test_longcat(self):
        old = {"user-current": {"code": 0, "data": {"name": "me"}},
               "summary": {"code": 500},  # An error in the body of a detail does not stop the check.
               "tokenUsage": {"data": {"usage": {"totalToken": 1000, "availableToken": 600}}},
               "pending-fuel-packages": {"data": {"totalQuota": 100, "list": [{"availableToken": 30}]}}}
        self.assertEqual(left(check(longcat, old, LONGCAT_COOKIE="a=b")), {"Quota": 0.6, "Fuel packs": 0.3})
        new = {"user-current": {"data": {}},
               "summary": {"data": {"currentLot": {"status": "ACTIVE", "totalToken": 10, "consumedToken": 1}}},
               "pending-fuel-packages": {"data": {"totalQuota": 100, "list": [{}]}}}
        self.assertEqual(left(check(longcat, new, LONGCAT_COOKIE="a=b")), {"Quota": 0.9, "Fuel packs": 1})
        with provider({"user-current": {"code": 401}}, LONGCAT_COOKIE="a=b"):
            self.assertRaises(SignInAgain, longcat.SOURCES[0].fetch)

    def test_siliconflow(self):
        out = siliconflow.parse({"code": 20000, "status": True, "data": {"totalBalance": "3.5"}})
        self.assertEqual(money(out), {"Balance": "$3.50 left"})
        wallet = {"code": 20000, "data": {"financialInfo": {"balance": "12340000000000"}}}
        with patch.object(siliconflow, "request", side_effect=["subject", wallet]) as sent:
            [out] = siliconflow.fetch_china("a=b")
        self.assertEqual(money(out), {"Balance": "¥12.34 left"})
        self.assertEqual(sent.call_args.args[1]["x-subject-id"], "subject")

    def test_deepseek_does_not_compare_dollars_with_yuan(self):
        def balances(usd, cny):
            out = deepseek.parse({"balance_infos": [{"currency": "CNY", "total_balance": cny},
                                                    {"currency": "USD", "total_balance": usd}]})
            return [w["money"] for w in out["windows"]]

        self.assertEqual(balances("5.00", "8.00"), ["¥8.00 left", "$5.00 left"])
        self.assertEqual(balances("5.00", "0.00"), ["$5.00 left"])
        self.assertEqual(balances("0.00", "0.00"), ["¥0.00 left"])

    def test_sakana(self):
        reply = {"window_usage": {"usage_percent": 20}, "weekly_usage": None,
                 "pay_as_you_go": {"available_amount_micro_usd": 2_500_000}}
        out = sakana.parse({**reply, "billing_mode": "subscription"})
        self.assertEqual((left(out)["5 hours"], money(out)["Balance"]), (0.8, "$2.50 left"))
        self.assertEqual(list(left(sakana.parse({**reply, "billing_mode": "payasyougo"}))), ["Balance"])


if __name__ == "__main__":
    unittest.main()
