import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import limits
from limits import aerostack, cosmic, lumo, muse
from limits.common import LimitError
from tests.provider import check, left, money, provider, times

NOW = 1_800_000_000


class Tools(unittest.TestCase):
    def test_aerostack(self):
        def ask(used, limit):
            reply = {"usage": {"ai_tokens": {"used": used, "limit": limit}}, "tier": "pro"}
            return check(aerostack, {"/billing/usage": reply}, AEROSTACK_TOKEN="t")

        self.assertEqual((left(ask(150, 100)), money(ask(150, 100))), ({"Month": 0}, {"Month": "150 of 100 tokens"}))
        self.assertEqual((left(ask(0, 0)), money(ask(7, None))), ({"Month": None}, {"Month": "7 tokens used"}))

    def test_cosmic_limits_as_text(self):
        reply = {"usage": {"ai": {"input_tokens": 600000, "output_tokens": 5}},
                 "plan_info": {"ai_tokens": {"max_input": "1.5M", "max_output": "Unlimited"}}}
        got = check(cosmic, {"?project_id=a%2Fb": reply}, COSMIC_TOKEN="t", COSMIC_PROJECT_ID="a/b")
        self.assertEqual(money(got), {"Input": "600,000 of 1,500,000 tokens", "Output": "5 tokens used"})
        self.assertEqual(left(got), {"Input": .6, "Output": None})

    def test_lumo_logins(self):
        with tempfile.TemporaryDirectory() as folder:
            account = {"store": "file", "api_url": "https://lumo.proton.me/api", "client_id": "linux-lumo-cli"}
            Path(folder, "account.json").write_text(json.dumps(account))
            Path(folder, "credentials.json").write_text('{"tokens": {"uid": "u", "access_token": "a"}}')
            replies = {"/lumo-credit": {"Code": 1000, "Balance": "10.500"}}
            self.assertEqual(money(check(lumo, replies, LUMO_HOME=folder)), {"API balance": "10.50 credits left"})
            with provider(replies, LUMO_HOME=folder) as asked:
                lumo.fetch()
            self.assertEqual((asked[0].get_header("Authorization"), asked[0].get_header("X-pm-appversion")),
                             ("Bearer a", "linux-lumo-cli@0.6.8"))
            # A login for another server is not sent to this one.
            Path(folder, "account.json").write_text(json.dumps({**account, "api_url": "https://lumo.example/api"}))
            with provider(replies, LUMO_HOME=folder) as asked, self.assertRaises(LimitError):
                lumo.fetch()
            self.assertEqual(asked, [])

    def test_lumo_cookie(self):
        with provider({"/lumo-credit": {"Code": 1000, "Balance": "-2"}}, LUMO_COOKIE="Cookie: AUTH-u1=t=") as asked:
            got, = lumo.fetch()
        self.assertEqual((asked[0].get_header("Cookie"), asked[0].get_header("X-pm-uid")), ("AUTH-u1=t=", "u1"))
        self.assertEqual(money(got), {"API balance": "0 credits left"})
        for pasted in ("AUTH-u1=t; other=1", "AUTH-u1==t", "other=1"):
            with provider({}, LUMO_COOKIE=pasted) as asked, self.assertRaises(LimitError):
                lumo.fetch()
            self.assertEqual(asked, [])


class Muse(unittest.TestCase):
    QUOTA = {"tier": "Power", "window_weighted_limit": "20000000000", "window_duration_secs": 18000,
             "weekly_weighted_limit": "60000000000", "weekly_resets_at": NOW + 90000, "window_weighted_used": "5000000000",
             "weekly_weighted_used": "6000000000", "window_resets_at": NOW + 9000}

    def ask(self, *quotas):
        teams = [{"team_id": id, "team_name": f"Team {id}"} for id in range(len(quotas))]
        replies = {"/teams": {"teams": teams}, **{f"/teams/{id}/subscription-quota": quota for id, quota in enumerate(quotas)}}
        with provider(replies) as asked, mock.patch.object(muse, "time", return_value=NOW):
            reports = muse.fetch("synthetic")
        self.assertEqual(asked[0].get_header("Cookie"), "llama_dev_sess=synthetic")
        return reports

    def one(self, **change):
        return self.ask({"subscription_quota": {**self.QUOTA, **change}})[0]

    def test_reading(self):
        got = self.one()
        self.assertEqual((left(got), times(got)["5 hours"]), ({"5 hours": .75, "Week": .9}, (NOW + 9000, 18000)))
        self.assertEqual((got["account"], got["plan"], got["logs"]), ("Team 0", "Power", "meta"))

    def test_a_past_window_is_full_again(self):
        for change in ({"window_resets_at": NOW - 1}, {"window_resets_at": None, "window_weighted_used": "0"}):
            got = self.one(**change)
            self.assertEqual((left(got)["5 hours"], times(got)["5 hours"][0]), (1, None))

    def test_a_reading_that_is_not_true_now_is_an_error(self):
        for change in ({"window_resets_at": None}, {"weekly_resets_at": NOW - 1}, {"window_weighted_limit": "0"},
                       {"weekly_weighted_limit": None}):
            with self.assertRaises(LimitError):
                self.one(**change)

    def test_one_team_does_not_hide_another(self):
        good = {"subscription_quota": self.QUOTA}
        self.assertEqual([r["account"] for r in self.ask(500, {"subscription_quota": None}, good)], ["Team 2"])


class Listing(unittest.TestCase):
    def test_every_further_setting_has_a_field(self):
        """The app shows only these, so a setting that is not here cannot be set in it."""
        with provider({}):
            fields = {s["id"]: [f["name"] for f in s["settings"]] for s in limits.listing()}
        self.assertEqual(fields["futureagi"], ["FI_API_KEY", "FI_SECRET_KEY"])
        self.assertEqual(fields["newapi"], ["NEWAPI_BASE_URL", "NEWAPI_API_KEY", "NEWAPI_ACCESS_TOKEN", "NEWAPI_USER_ID"])
        self.assertEqual(fields["helmcode"], ["HELMCODE_COOKIE", "HELMCODE_TENANT"])


if __name__ == "__main__":
    unittest.main()
