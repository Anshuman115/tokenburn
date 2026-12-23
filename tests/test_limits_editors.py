"""Limit checks of the editors, agents and gateways, on made-up replies shaped like the upstream fixtures."""
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import common
from limits import (
    amp,
    augment,
    capy,
    cline,
    codebuff,
    coderabbit,
    commandcode,
    devin,
    factory,
    gitkraken,
    grok,
    ibmbob,
    jetbrains,
    kilo,
    kiro,
    raycast,
    replicate,
    v0,
    vercel,
    vscode,
    warp,
    windsurf,
    xai,
    xapi,
    xkiro,
    zed,
)
from limits.common import BROWSER, LimitError, RateLimited, SignInAgain

LATER = "2999-01-01T00:00:00Z"


def lefts(report):
    return [None if w["left"] is None else round(w["left"], 4) for w in report["windows"]]


def names(report):
    return [w["name"] for w in report["windows"]]


def money(report):
    return [w["money"] for w in report["windows"]]


def table(path, name, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute(f"CREATE TABLE {name} (key TEXT, value)")
    db.executemany(f"INSERT INTO {name} VALUES (?, ?)", rows)
    db.commit()
    db.close()


def proto(number, value):
    def varint(n):
        out = bytearray()
        while n >= 0x80:
            out.append(n & 0x7F | 0x80)
            n >>= 7
        return bytes(out + bytes([n]))

    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    return varint(number << 3 | 2) + varint(len(value)) + value


class Isolated(unittest.TestCase):
    """No real settings, shell variables or editor data."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for patcher in (mock.patch.object(common, "CONFIG", self.home / "config.json"),
                        mock.patch.dict(os.environ, {}, clear=True),
                        mock.patch.object(vscode, "app_support", lambda name: self.home / name)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, value):
        path = self.home / name
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return path


class Grok(Isolated):
    WEEK = {"type": "USAGE_PERIOD_TYPE_WEEKLY", "start": "2026-07-22T00:00:00+00:00", "end": "2026-07-29T00:00:00+00:00"}

    def test_weekly_credits(self):
        r = grok.parse({"config": {"creditUsagePercent": 25, "prepaidBalance": {"val": "500"}, "currentPeriod": self.WEEK}})
        self.assertEqual((names(r), lefts(r)), (["Week", "Prepaid credits"], [0.75, None]))
        self.assertEqual(money(r)[1], "$5.00 left")

    def test_an_unused_week_has_no_percentage(self):
        r = grok.parse({"config": {"currentPeriod": self.WEEK, "onDemandCap": {"val": 0}, "onDemandUsed": {"val": 0}}})
        self.assertEqual((names(r), lefts(r)), (["Week"], [1]))

    def test_products_share_one_allowance(self):
        r = grok.parse({"config": {"currentPeriod": self.WEEK, "productUsage": [{"usagePercent": 10}, {"usagePercent": 5}]}})
        self.assertEqual(lefts(r), [0.85])

    def test_oidc_login_wins_and_expiry_asks_for_sign_in(self):
        saved = {"https://accounts.x.ai/sign-in": {"key": "old"},
                 "https://auth.x.ai::client": {"key": "new", "expires_at": LATER}}
        self.assertEqual(grok.login(saved)["key"], "new")
        cursor = {"cursor::session": {"key": "x", "oidc_issuer": "https://cursor.com"}, "https://evilx.ai::a": {"key": "x"}}
        with self.assertRaises(SignInAgain):  # Another company's login must not go to xAI.
            grok.login(cursor)
        with self.assertRaises(SignInAgain):
            grok.login({"https://auth.x.ai::client": {"key": "x", "expires_at": "2000-01-01T00:00:00Z"}})

    def test_reset_expiries(self):
        live = proto(10, b"a") + proto(30, proto(1, 2000000000))
        gone = proto(10, b"b") + proto(30, proto(1, 1700000000))
        message = proto(10, live) + proto(10, gone)
        frame = b"\0" + len(message).to_bytes(4, "big") + message
        trailer = b"\x80" + (3).to_bytes(4, "big") + b"ok:"
        self.assertEqual(grok.reset_expiries(frame + trailer, 1800000000), [2000000000])

    def test_no_failure_of_the_resets_hides_the_weekly_limit(self):
        for error in (RateLimited(60), SignInAgain("no", 401)):
            with mock.patch.object(grok, "request", side_effect=error):
                self.assertEqual(grok.saved_resets("k"), [])
        with self.assertRaises(ValueError):  # request() turns this into a LimitError.
            grok.reset_expiries(b"\0" + (1).to_bytes(4, "big") + b"\x80", 0)


class XApis(Isolated):
    def test_xai_ledger_is_negative_cents(self):
        preview = {"coreInvoice": {"amountAfterVat": "300", "prepaidCreditsUsed": {"val": "100"}}}
        self.assertEqual(money(xai.parse({"total": {"val": "-1250"}}, preview)), ["$12.50 left", "$10.50 left"])
        self.assertEqual(money(xai.parse({"total": {"val": "-1250"}}, {})), ["$12.50 left"])

    def test_x_adds_free_credits_and_asks_for_both_cookies(self):
        replies = [{"account": {"id": 7}}, {"credits": {"balance": 4}, "freeCredits": {"balance": 1.5}}]
        with mock.patch.object(xapi, "request", side_effect=replies) as ask:
            self.assertEqual(money(xapi.fetch('x={"a"}; auth_token=a; ct0=b')[0]), ["$5.50 left"])
        self.assertEqual(ask.call_args.args[1]["X-CSRF-Token"], "b")
        with self.assertRaises(SignInAgain):
            xapi.fetch("auth_token=a")

    def test_x_answers_400_to_an_expired_cookie(self):
        with mock.patch.object(xapi, "request", side_effect=LimitError("error 400", 400)), self.assertRaises(SignInAgain):
            xapi.fetch("auth_token=a; ct0=b")


class Devin(Isolated):
    def parse(self, info=None, **plan):
        return devin.parse({"userStatus": {"planStatus": {**plan, "planInfo": info or {}}}})

    def test_quotas_and_omitted_zero(self):
        r = self.parse({"planName": "Pro"}, dailyQuotaRemainingPercent=40, weeklyQuotaResetAtUnix="1800000000",
                       overageBalanceMicros="2500000")
        self.assertEqual((names(r), lefts(r)), (["Day", "Week", "Extra usage balance"], [0.4, 0, None]))
        self.assertEqual((r["plan"], money(r)[2]), ("Pro", "$2.50 left"))

    def test_minus_one_is_unlimited(self):
        r = self.parse(dailyQuotaRemainingPercent=-1, weeklyQuotaRemainingPercent=50)
        self.assertEqual((lefts(r), money(r)), ([None, 0.5], ["Unlimited", None]))

    def test_weekly_only_plan_uses_daily_field(self):
        r = self.parse({"hideDailyQuota": True}, dailyQuotaRemainingPercent=70)
        self.assertEqual((names(r), lefts(r)), (["Week"], [0.7]))

    def test_desktop_key_goes_only_to_its_own_server(self):
        path = vscode.state_file("Devin")
        table(path, "ItemTable", [("windsurfAuthStatus", json.dumps({"apiKey": "k"}))])
        self.assertEqual(devin.desktop_key(), "k")
        path.unlink()
        table(path, "ItemTable", [("windsurfAuthStatus", json.dumps({"apiKey": "k", "apiServerUrl": "https://example.test"}))])
        with self.assertRaisesRegex(LimitError, "another server"):
            devin.desktop_key()


class Windsurf(Isolated):
    def fetch(self, plan):
        path = vscode.state_file("Windsurf")
        path.unlink(missing_ok=True)
        table(path, "ItemTable", [("windsurf.settings.cachedPlanInfo", json.dumps(plan).encode("utf-16-le"))])
        return windsurf.fetch()[0]

    def test_percentages_win_over_counts(self):
        counts = {"flowActions": 200, "remainingFlowActions": 50}
        r = self.fetch({"quotaUsage": {"dailyRemainingPercent": 80, "weeklyRemainingPercent": 54}, "usage": counts})
        self.assertEqual((names(r), lefts(r)), (["Day", "Week"], [0.8, 0.54]))
        r = self.fetch({"usage": counts})
        self.assertEqual((lefts(r), money(r)), ([0.25], ["150 of 200 flow actions"]))


class Kiro(Isolated):
    def test_overage_is_not_plan_usage(self):
        r = kiro.parse({"usageBreakdownList": [{"resourceType": "CREDIT", "currentUsageWithPrecision": 1100,
                                                "usageLimitWithPrecision": 1000, "currentOveragesWithPrecision": 100,
                                                "overageCapWithPrecision": 400, "nextDateReset": 1800000000}],
                        "overageConfiguration": {"overageStatus": "ENABLED"}})
        self.assertEqual((names(r), lefts(r)), (["Month", "Overage"], [0, 0.75]))

    def test_bonus_hides_plan_share(self):
        r = kiro.parse({"usageBreakdownList": [{
            "resourceType": "CREDIT", "currentUsageWithPrecision": 60, "usageLimitWithPrecision": 50,
            "bonuses": [{"displayName": "Trial", "currentUsage": 25, "usageLimit": 100}]}]})
        self.assertEqual((names(r), lefts(r)), (["Trial"], [0.75]))

    def test_login_and_region(self):
        path = self.home / "data.sqlite3"
        table(path, "auth_kv", [("kirocli:social:token", json.dumps({"access_token": "t"}))])
        table(path, "state", [("api.codewhisperer.profile",
                               json.dumps({"arn": "arn:aws:codewhisperer:eu-central-1:1:profile/x"}))])
        with mock.patch.object(kiro, "state_file", return_value=path):
            token, arn = kiro.login()
        self.assertEqual((token, kiro.endpoint(arn)), ("t", "https://q.eu-central-1.amazonaws.com/"))
        with self.assertRaises(LimitError):
            kiro.endpoint("arn:aws:codewhisperer:ap-south-1:1:profile/x")

    def test_xkiro(self):
        r = xkiro.parse({"free_tokens": {"used_today": 250, "limit_per_day": 1000}, "plan": None}, 86400 * 5 + 7)
        self.assertEqual((lefts(r), r["windows"][0]["resetsAt"], r["plan"]), ([0.75], 86400 * 6, "Pay as you go"))
        r = xkiro.parse({"free_tokens": {"used_today": 0, "limit_per_day": None}}, 0)
        self.assertEqual((lefts(r), money(r)), ([None], ["0 tokens used"]))


class Factory(Isolated):
    def test_rate_limit_pools(self):
        windows = factory.token_windows({
            "standard": {"fiveHour": {"usedPercent": 10, "secondsRemaining": 60},
                         "weekly": {"usedPercent": 90, "windowEnd": 1000}},
            "core": {"fiveHour": {"usedPercent": 0}}}, 2000)
        # The ended week counts as unused, and the core pool that was never used is left out.
        self.assertEqual([(w["name"], w["left"], w["resetsAt"]) for w in windows], [("5 hours", 0.9, 2060), ("Week", 1, None)])

    def test_used_ratio(self):
        for used, allowance, ratio, share in ((250, 1000, 0, 0.25), (900, 1000, 0.5, 0.5), (100, 1000, None, 0.1),
                                              (5, 0, 40, 0.4), (5, 1000, 40, 0.005), (5, 0, None, None)):
            self.assertEqual(factory.share_used(used, allowance, ratio), share)

    def test_an_allowance_with_no_limit_has_no_token_text(self):
        [window] = factory.older_windows({"standard": {"userTokens": 5, "totalAllowance": 10 ** 13, "usedRatio": 0.2}})
        self.assertEqual((window["left"], window["money"]), (0.8, None))

    def test_key_from_env_file_then_plain_login_but_not_an_encrypted_one(self):
        with mock.patch.object(factory, "FOLDER", self.home):
            login = self.write("auth.encrypted", "bm9uY2U=:dGFn:Y2lwaGVy")
            self.assertIsNone(factory.saved_key())
            login.write_text('{"access_token": "old"}')
            self.assertEqual(factory.saved_key(), "old")
            self.write(".env", "OTHER=1\nexport FACTORY_API_KEY='fk-1' # mine\n")
            self.assertEqual(factory.saved_key(), "fk-1")


class Augment(unittest.TestCase):
    def test_both_formats(self):
        old = ("Max Plan 450,000 credits / month\n11,657 remaining · 953,170 / 964,827 credits used\n"
               "2 days remaining in this billing cycle (ends 1/8/2026)")
        new = ("319,054 credits remaining                     Max Plan\n450,000 credits / month\n"
               "9 days remaining in this billing cycle (ends 6/9/2026)")
        self.assertEqual(lefts(augment.parse(old)), [round(11657 / 964827, 4)])
        self.assertEqual(lefts(augment.parse(new)), [round(319054 / 450000, 4)])
        self.assertEqual(augment.parse(new)["plan"], "Max")
        with self.assertRaises(SignInAgain):
            augment.parse("Authentication failed")


class Amp(unittest.TestCase):
    def test_free_and_credits(self):
        r = amp.parse("Signed in as someone@example.test (org)\n"
                      "**Amp Free:** $4.00/$10.00 remaining (replenishes +$0.50/hour)\n"
                      "Individual credits: $17.23 remaining\nWorkspace team: -$0.02 remaining", 1000)
        self.assertEqual(names(r), ["Free", "Credits", "Workspace team"])
        self.assertEqual((r["account"], r["plan"], r["windows"][0]["resetsAt"]), ("someone@example.test", "Free", 1000 + 12 * 3600))
        self.assertEqual(money(r)[1:], ["$17.23 left", "-$0.02 left"])

    def test_tier_and_subscription(self):
        r = amp.parse("Amp Megawatt Tier: agent usage $15 of $60 remaining (25%), orb usage 100h of 200h "
                      "a1.small orb hours remaining (50%) - period 2026-09-18 to 2026-10-18", 0)
        self.assertEqual((r["plan"], lefts(r)), ("Megawatt", [0.25, 0.5]))
        self.assertEqual(r["windows"][0]["resetsAt"], datetime(2026, 10, 18, tzinfo=timezone.utc).timestamp())
        r = amp.parse("Amp Kilowatt Subscription: 68% other usage and 97% orb usage remaining - "
                      "resets upon renewal in 5 days", 0)
        self.assertEqual((r["plan"], lefts(r), r["windows"][0]["resetsAt"]), ("Kilowatt", [0.68, 0.97], 5 * 86400))

    def test_enterprise_workspace_and_an_empty_tier(self):
        r = amp.parse("Workspace acme: usage paid by your enterprise - https://ampcode.com/workspaces/acme", 0)
        self.assertEqual((names(r), money(r)), (["Workspace acme"], ["Paid by your enterprise"]))
        r = amp.parse("Amp Megawatt Tier: agent usage $0 of $0 remaining - resets upon renewal in 27 days", 0)
        self.assertEqual((lefts(r), money(r)), ([None], ["$0.00 left"]))


class Warp(unittest.TestCase):
    def test_bonus_grants_from_user_and_workspaces(self):
        grant = {"requestCreditsGranted": 100, "requestCreditsRemaining": 50, "expiration": LATER}
        r = warp.parse({"data": {"user": {"user": {
            "requestLimitInfo": {"isUnlimited": False, "requestLimit": 1000, "requestsUsedSinceLastRefresh": 100,
                                 "nextRefreshTime": LATER},
            "bonusGrants": [grant], "workspaces": [{"bonusGrantsInfo": {"grants": [grant]}}]}}}})
        self.assertEqual((lefts(r), money(r)), ([0.9, 0.5], ["100 of 1,000 credits", "100 of 200 credits"]))


class Zed(unittest.TestCase):
    def test_edit_predictions(self):
        for limit, left in (({"limited": 20}, 0.75), (20, 0.75), ("unlimited", None)):
            r = zed.parse({"user": {"github_login": "someone"}, "plan": {
                "plan_v3": "zed_pro", "usage": {"edit_predictions": {"used": 5, "limit": limit}},
                "has_overdue_invoices": False, "subscription_period": {"started_at": LATER, "ended_at": LATER}}})
            self.assertEqual((r["plan"], lefts(r)), ("Zed Pro", [left]))

    def test_keychain_login(self):
        replies = [mock.Mock(returncode=0, stdout='    "acct"<blob>="123"\n'), mock.Mock(returncode=0, stdout="tok\n")]
        with mock.patch.object(zed.subprocess, "run", side_effect=replies):
            self.assertEqual(zed.credentials(), "123 tok")


class JetBrains(unittest.TestCase):
    def test_quota_file(self):
        quota = {"type": "Available", "current": "900", "maximum": "999",
                 "tariffQuota": {"current": "250", "maximum": "1000"},
                 "topUpQuota": {"maximum": "500000", "available": "250000"}}
        for top_up, left in ((quota, [0.75, None]), ({"current": "250", "maximum": "1000"}, [0.75])):
            values = [json.dumps(value).replace('"', "&quot;") for value in (top_up, {"next": LATER})]
            r = jetbrains.parse('<application><component name="AIAssistantQuotaManager2">'
                                f'<option name="quotaInfo" value="{values[0]}"/><option name="nextRefill" value="{values[1]}"/>'
                                "</component></application>")
            self.assertEqual(lefts(r), left)
        self.assertIsNotNone(r["windows"][0]["resetsAt"])
        r = jetbrains.parse('<a><component name="AIAssistantQuotaManager2"><option name="quotaInfo" value="'
                            + json.dumps(quota).replace('"', "&quot;") + '"/></component></a>')
        self.assertEqual(money(r)[1], "2.50 credits left")


class Gateways(unittest.TestCase):
    def test_vercel_month_caps_the_five_hours(self):
        reply = {"balance": "3.50", "total_used": "1", "token_pass": {
            "remaining": "2", "resets_at": LATER, "window": {"limit": "10", "used": "1", "resets_at": "2026-01-01T00:00:00Z"}}}
        r = vercel.parse_credits(reply)
        self.assertEqual((lefts(r), money(r)), ([None, 0.2, None], ["$3.50 left", None, "$2.00 left"]))
        self.assertEqual(r["windows"][1]["resetsAt"], r["windows"][2]["resetsAt"])

    def test_vercel_budget_prefers_personal_over_default(self):
        base = {"scopeType": "user", "scopeId": "usr_u1", "active": True, "archived": False, "refreshPeriod": "weekly"}
        budgets = [{**base, "source": "default", "limitAmount": 100, "currentSpend": 0},
                   {**base, "limitAmount": 50, "currentSpend": 10}]
        now = datetime(2026, 1, 7, 12, tzinfo=timezone.utc)
        r = vercel.parse_budget({"id": "u1"}, budgets, now)
        self.assertEqual((lefts(r), money(r)), ([0.8], ["$10.00 of $50.00"]))
        self.assertEqual(r["windows"][0]["resetsAt"], datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp())
        with self.assertRaises(LimitError):
            vercel.parse_budget({"id": "u2"}, budgets, now)

    def test_v0(self):
        r = v0.parse({"billingType": "token", "data": {"balance": {"total": 20, "remaining": 5},
                                                       "billingCycle": {"end": 1800000000000}}},
                     {"limit": 100, "remaining": 90})
        self.assertEqual((lefts(r), money(r)), ([0.25, 0.9], ["15 of 20 credits", None]))
        r = v0.parse({"billingType": "legacy", "data": {"limit": 10, "remaining": 1}}, {"limit": 100})
        self.assertEqual(lefts(r), [0.1])

    def test_replicate(self):
        html = ('<script id="react-component-props-1" type="application/json">{broken</script>'
                '<script id="react-component-props-2" type="application/json">'
                '{"a": [{"account": {"kind": "organization", "username": "acme"}}]}</script>')
        self.assertEqual(replicate.account_of(html)["username"], "acme")
        invoices = [{"type": "monthly-usage", "ended_before": "2000-01-01T00:00:00Z",
                     "total_cost_before_adjustments": "9"},
                    {"type": "monthly-usage", "ended_before": None, "total_cost_before_adjustments": "1.5"}]
        self.assertEqual(money(replicate.parse("acme", invoices, 4, 1800000000)), ["$1.50 used", "$4.00 left"])
        with self.assertRaises(SignInAgain):
            replicate.account_of("<title>Sign in | Replicate</title>")


class Others(Isolated):
    def test_gitkraken(self):
        r = gitkraken.parse({"data": {"used": 10, "limit": 40, "resetsOn": LATER, "organization": {"used": 5, "limit": -1}}})
        self.assertEqual((lefts(r), money(r)), ([0.75, None], ["10 of 40 credits", "5 credits used, unlimited"]))

    def test_coderabbit(self):
        r = coderabbit.parse("Plan: Pro\nYour reviews: 12\nPeriod resets: in 3 days\n")
        self.assertEqual((r["plan"], money(r)), ("Pro", ["12 reviews, resets in 3 days"]))
        with self.assertRaises(SignInAgain):
            coderabbit.parse("Error: not authenticated")

    def test_raycast_looks_like_a_browser_and_sends_only_its_cookies(self):
        reply = {"remaining_balance_credits": "30", "total_balance_credits": 120,
                 "funding_subscription": {"tier": "pro_plus"}}
        with mock.patch.object(raycast, "request", return_value=reply) as ask:
            r = raycast.fetch("Cookie: other=1; __raycast_session=s; csrf_token=c")[0]
        headers = ask.call_args.args[1]
        self.assertEqual((headers["Cookie"], headers["User-Agent"]), ("__raycast_session=s; csrf_token=c", BROWSER))
        self.assertEqual((r["plan"], lefts(r)), ("Pro+", [0.25]))
        with self.assertRaises(SignInAgain):
            raycast.fetch("other=1")

    def test_codebuff(self):
        r = codebuff.parse({"usage": "25", "quota": "100", "remainingBalance": "75"},
                           {"rateLimit": {"weeklyUsed": 1, "weeklyLimit": 4}, "subscription": {"tier": "pro"}})
        self.assertEqual((r["plan"], lefts(r)), ("Pro", [0.75, 0.75]))
        r = codebuff.parse({"remainingBalance": 70}, {})
        self.assertEqual((lefts(r), money(r)), ([None], ["70 credits left"]))  # Not used up.
        with self.assertRaises(LimitError):
            codebuff.parse({}, {})

    def test_commandcode(self):
        reply = {"credits": {"monthlyCredits": 15, "purchasedCredits": 0, "freeCredits": 2},
                 "windowLimits": {"fiveHour": {"used": 1, "cap": 4, "resetAt": 0}}}
        r = commandcode.parse(reply, {"planId": "individual-pro", "status": "active"})
        self.assertEqual((r["plan"], names(r), lefts(r)), ("Pro", ["5 hours", "Month", "Free credits"], [0.75, 0.5, None]))
        self.assertIsNone(r["windows"][0]["resetsAt"])
        self.assertEqual(money(commandcode.parse(reply, {}))[1], "$15.00 left")

    def test_kilo(self):
        def entry(value):
            return {"result": {"data": {"json": value}}}

        blocks = entry({"creditBlocks": [{"amount_mUsd": 20_000_000, "balance_mUsd": 5_000_000}]})
        r = kilo.parse([blocks, entry({"subscription": {"tier": "tier_49", "currentPeriodUsageUsd": 10,
                                                        "currentPeriodBaseCreditsUsd": 49, "currentPeriodBonusCreditsUsd": 1}})])
        self.assertEqual((r["plan"], lefts(r)), ("Pro", [0.25, 0.8]))
        self.assertEqual(lefts(kilo.parse([blocks, entry(None)])), [0.25])
        with self.assertRaises(SignInAgain):
            kilo.parse([{"error": {"json": {"data": {"code": "UNAUTHORIZED"}}}}, entry({})])

    def test_clinepass(self):
        r = cline.parse({"success": True, "data": {"limits": [{"type": "weekly", "percentUsed": 30},
                                                              {"type": "new_kind", "percentUsed": 1}]}})
        self.assertEqual((names(r), lefts(r)), (["Week"], [0.7]))
        with self.assertRaises(LimitError):
            cline.parse({"success": True, "data": {"limits": []}})

    def test_cline_sign_in_wins_over_key_and_expires(self):
        auth = {"accessToken": "a", "expiresAt": 4_000_000_000_000}
        saved = {"providers": {"cline": {"settings": {"apiKey": "k", "auth": auth}}}}
        os.environ["CLINE_PROVIDER_SETTINGS_PATH"] = str(self.write("providers.json", saved))
        self.assertEqual(cline.saved_login(), "workos:a")
        auth["expiresAt"] = 1000
        self.write("providers.json", saved)
        with self.assertRaises(SignInAgain):
            cline.saved_login()

    def test_ibmbob(self):
        instance = {"instance_id": "i", "user_id": "u", "plan_name": "Pro", "name": "Work"}
        team = {"id": "t", "name": "Platform", "budget_limit": 40}
        r = ibmbob.parse([(instance, team, {"usage": 10, "budget_limit": None}),
                          (instance, {**team, "name": "Work"}, {"usage": 10, "budget_limit": -1})])
        self.assertEqual((names(r), lefts(r)), (["Month, Work, Platform", "Month, Work"], [0.75, None]))
        self.assertEqual(ibmbob.authorization("plain-key"), {"Authorization": "Apikey plain-key"})
        self.assertEqual(ibmbob.regional("eu-de.bob.ibm.com"), "https://api.eu-de.bob.ibm.com")
        for host in ("example.test/x.bob.ibm.com", "user@evil.bob.ibm.com:1", "bob.ibm.com.example.test"):
            with self.assertRaises(LimitError):
                ibmbob.regional(host)

    def test_capy(self):
        r = capy.parse({"unlimited": False, "grantedDollars": 320, "remainingDollars": -3.25, "included": [
            {"feature": "review_credits", "unit": "credits", "granted": 100, "remaining": 72},
            {"feature": "machine_minutes", "unit": "hours", "remaining": 2}]})
        self.assertEqual((names(r), lefts(r)), (["Credits", "Reviews"], [0, 0.72]))
        self.assertEqual(money(r), ["$323.25 of $320.00", "28 of 100 credits"])
        r = capy.parse({"unlimited": False, "grantedDollars": 10, "remainingDollars": 25})
        self.assertEqual((lefts(r), money(r)), ([None], ["$25.00 left"]))


if __name__ == "__main__":
    unittest.main()
