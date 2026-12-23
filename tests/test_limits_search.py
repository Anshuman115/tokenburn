import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from limits import exa, linkup, parallel, sofya, tavily
from limits.common import LimitError, SignInAgain
from tests.provider import check, left, money, provider, times


class Search(unittest.TestCase):
    def test_exa_asks_for_this_month(self):
        with provider({}, EXA_API_KEY_ID="id/1", EXA_SERVICE_KEY="s"), \
                mock.patch.object(exa, "request", return_value={"total_cost_usd": 1.234}) as ask:
            got, = exa.fetch("s")
        url = urlsplit(ask.call_args.args[0])
        query = parse_qs(url.query)
        self.assertEqual(url.path, "/team-management/api-keys/id%2F1/usage")
        self.assertRegex(query["start_date"][0], r"^\d{4}-\d\d-01T00:00:00\.000Z$")
        self.assertRegex(query["end_date"][0], rf"^{query['start_date'][0][:7]}-\d\dT\d\d:\d\d:\d\d\.000Z$")
        self.assertEqual(money(got), {"Month": "$1.23 used"})
        with provider({}, EXA_API_KEY_ID="..") as asked, self.assertRaises(LimitError):
            exa.fetch("s")
        self.assertEqual(asked, [])

    def test_linkup(self):
        self.assertEqual(money(check(linkup, {"/balance": {"balance": -7}}, LINKUP_API_KEY="k")), {"Balance": "-$7.00 left"})

    def test_parallel_counts_cents(self):
        reply = {"kind": "ok", "data": {"balance": 12345, "pendingDebitBalanceCents": 150}}
        self.assertEqual(money(check(parallel, {"/refresh-balance": reply}, PARALLEL_COOKIE="a=1")),
                         {"Balance": "$123.45 left", "Pending debit": "$1.50"})

    def test_parallel_login_page_means_signed_out(self):
        with self.assertRaises(SignInAgain):
            check(parallel, {"/refresh-balance": "\n<!DOCTYPE html><title>Sign in</title>"}, PARALLEL_COOKIE="a=1")

    def test_sofya_reset_skips_bought_credits(self):
        reply = {"credits": 1034, "plan_credits": 997, "purchased_credits": 37, "is_free_tier": True,
                 "credits_reset_at": "2026-11-04T12:00:00Z"}
        got = check(sofya, {"/auth/me": reply}, SOFYA_API_KEY="k")
        self.assertEqual(money(got)["Available"], "1,034 credits left")
        self.assertEqual([reset for reset, _ in times(got).values()], [1793793600, 1793793600, None])
        got = check(sofya, {"/auth/me": {**reply, "is_free_tier": False}}, SOFYA_API_KEY="k")
        self.assertEqual(({reset for reset, _ in times(got).values()}, got["plan"]), ({None}, "Pay as you go"))

    def test_tavily(self):
        reply = {"key": {"usage": 150, "limit": 200}, "account": {
            "current_plan": "Bootstrap", "plan_usage": 500, "plan_limit": 1000, "paygo_usage": 25, "paygo_limit": 100}}
        self.assertEqual(left(check(tavily, {"/usage": reply}, TAVILY_API_KEY="k")),
                         {"Plan": .5, "API key": .25, "Pay as you go": .75})
        # An unlimited key still shows what it used.
        unlimited = {"key": {"usage": 150, "limit": None}, "account": {"plan_usage": 0, "plan_limit": 0}}
        self.assertEqual(money(check(tavily, {"/usage": unlimited}, TAVILY_API_KEY="k")),
                         {"Plan": "0 credits used", "API key": "150 credits used"})


if __name__ == "__main__":
    unittest.main()
