import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from limits import deepgram, elevenlabs, fal, flora, higgsfield, meshy, soniox, tripo
from limits.common import LimitError, SignInAgain
from tests.provider import check, left, money, provider, times


class Media(unittest.TestCase):
    def test_deepgram_sums_every_project(self):
        row = {"requests": 2, "hours": 1.5, "total_hours": 2, "tokens_in": 10, "tokens_out": 5, "tts_characters": 1000}
        replies = {"/projects": {"projects": [{"project_id": "a"}, {"project_id": "b"}]},
                   "/a/usage/breakdown": {"start": "2026-01-01", "end": "2026-02-01", "results": [row, {"requests": None}]},
                   "/b/usage/breakdown": {"start": "2026-01-02", "end": "2026-02-02", "results": [row]}}
        self.assertEqual(money(check(deepgram, replies, DEEPGRAM_API_KEY="k")), {
            "Requests": "4 used", "Audio": "3 hours used", "Billable audio": "4 hours used", "Tokens": "30 used",
            "Speech": "2,000 characters used", "Period": "2026-01-01 to 2026-02-02"})

    def test_deepgram_one_project_on_another_address(self):
        settings = {"DEEPGRAM_API_KEY": "k", "DEEPGRAM_PROJECT_ID": "a/b", "DEEPGRAM_API_URL": "https://eu.example/v1/"}
        with provider({"breakdown": {"results": []}}, **settings) as asked:
            deepgram.fetch("k")
        self.assertEqual([ask.full_url for ask in asked], ["https://eu.example/v1/projects/a%2Fb/usage/breakdown"])
        self.assertEqual(asked[0].get_header("Authorization"), "Token k")
        with provider({}, **{**settings, "DEEPGRAM_API_URL": "http://eu.example/v1"}) as asked, self.assertRaises(LimitError):
            deepgram.fetch("k")
        self.assertEqual(asked, [])

    def test_elevenlabs(self):
        reply = {"character_count": 250, "character_limit": 1000, "tier": "creator", "status": "past_due",
                 "voice_slots_used": 1, "voice_limit": 10, "professional_voice_slots_used": 0, "professional_voice_limit": 0,
                 "next_character_count_reset_unix": 2000000000}
        got = check(elevenlabs, {"api.elevenlabs.io/v1/user/subscription": reply}, ELEVENLABS_API_KEY="k")
        self.assertEqual(left(got), {"Credits": .75, "Voice slots": .9})
        self.assertEqual((times(got)["Credits"][0], got["plan"]), (2000000000, "Creator (past_due)"))

    def test_fal_balance_and_missing_credits(self):
        for currency, text in (("USD", "$12.50 left"), ("usd-ish", "$12.50 left"), ("EUR", "12.50 EUR left")):
            reply = {"username": "team", "credits": {"current_balance": "12.5", "currency": currency}}
            got = check(fal, {"?expand=credits": reply}, FAL_KEY="k")
            self.assertEqual((money(got), got["account"]), ({"Balance": text}, "team"))
        with self.assertRaises(LimitError):
            check(fal, {"?expand=credits": {"username": "team"}}, FAL_KEY="k")

    def test_flora_member_limit_only_for_the_caller(self):
        reply = {"available_cost": 5, "balance_scope": "caller", "member_limit": {"limit_cost": 50, "period": "month"},
                 "spend": {"status": "available", "total_cost": 2}}

        def ask(reply, workspace="ws_a1"):
            with provider({}, FLORA_WORKSPACE_ID=workspace), mock.patch.object(flora, "request", return_value=reply):
                return money(flora.fetch("k")[0])

        self.assertEqual(ask(reply), {"Balance": "$5.00 left", "Member limit": "$50.00 a month", "Month": "$2.00 used"})
        self.assertEqual(ask({**reply, "balance_scope": "workspace", "spend": {"status": "unavailable"}}),
                         {"Balance": "$5.00 left"})
        with self.assertRaises(LimitError):
            ask(reply, "../other")

    def test_higgsfield_login(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(higgsfield, "FOLDER", Path(folder)):
            login = {"access_token": "x", "token_type": "bearer", "expires_at": 1}
            Path(folder, "config.json").write_text('{"workspace_id": "ABC"}')
            Path(folder, "credentials.json").write_text(json.dumps(login))
            with provider({}) as asked, self.assertRaises(SignInAgain):
                higgsfield.fetch()
            self.assertEqual(asked, [])
            Path(folder, "credentials.json").write_text(json.dumps({**login, "expires_at": 4102444800}))
            with provider({"/account/balance": {"credits": 3.5}}) as asked:
                got, = higgsfield.fetch()
            self.assertEqual((asked[0].get_header("Authorization"), asked[0].get_header("Hf-workspace-id")), ("Bearer x", "abc"))
        self.assertEqual(money(got), {"Credits": "3.50 credits left"})

    def test_meshy_and_tripo(self):
        self.assertEqual(money(check(meshy, {"/balance": {"balance": 1200}}, MESHY_API_KEY="k")),
                         {"Balance": "1,200 credits left"})
        reply = {"code": 0, "data": {"balance": 90.126, "frozen": 10}}
        self.assertEqual(money(check(tripo, {"/balance": reply}, TRIPO_API_KEY="k")),
                         {"Balance": "90.13 credits left", "Reserved": "10.00 credits"})
        with self.assertRaises(LimitError):
            check(tripo, {"/balance": {**reply, "code": 1}}, TRIPO_API_KEY="k")

    def test_soniox_month_is_the_calendar_month(self):
        replies = {"/balance": {"available_balance_usd": "-2.5", "invoice_billing_enabled": False},
                   "/usage/monthly": {"usage_usd": "6", "monthly_budget_usd": "100", "month": "2026-12"}}
        got = check(soniox, replies, SONIOX_ORG_API_KEY="k")
        self.assertEqual(left(got), {"Month": .94, "Balance": None})
        self.assertEqual(times(got)["Month"], (1798761600, 31 * 86400))
        self.assertEqual(money(got), {"Month": "$6.00 of $100.00", "Balance": "-$2.50 left"})
        replies["/balance"]["invoice_billing_enabled"] = True
        self.assertNotIn("Balance", money(check(soniox, replies, SONIOX_ORG_API_KEY="k")))


if __name__ == "__main__":
    unittest.main()
