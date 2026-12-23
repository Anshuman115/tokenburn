"""Kilo Code credits and Kilo Pass. Format from CodexBar (MIT)."""
import json
from urllib.parse import quote

from common import HOME, setting

from .common import LimitError, SignInAgain, Source, amount, bearer, read_json, report, request

LOGIN = HOME / ".local/share/kilo/auth.json"
# Two tRPC calls in one request, neither of which takes an input.
URL = ("https://app.kilo.ai/api/trpc/user.getCreditBlocks,kiloPass.getState?batch=1&input="
       + quote('{"0":{"json":null},"1":{"json":null}}'))
TIERS = {"tier_19": "Starter", "tier_49": "Pro", "tier_199": "Expert"}


def answer(entry):
    if "error" in entry:
        if any(code in json.dumps(entry["error"]) for code in ("UNAUTHORIZED", "FORBIDDEN")):
            raise SignInAgain("Run `kilo auth login`")
        raise LimitError("Kilo could not report usage")
    data = entry["result"]["data"]
    return data.get("json", data) or {}


def parse(reply):
    """Amounts in _mUsd are millionths of a dollar."""
    credits, state = map(answer, reply)
    windows = []
    if blocks := credits.get("creditBlocks"):
        windows.append(amount("Credits", limit=sum(b["amount_mUsd"] for b in blocks) / 1e6,
                              left=sum(b["balance_mUsd"] for b in blocks) / 1e6, unit="$"))
    elif credits.get("totalBalance_mUsd") is not None:
        windows.append(amount("Credits", left=credits["totalBalance_mUsd"] / 1e6, unit="$"))
    plan = state.get("subscription") or {}
    if (base := plan.get("currentPeriodBaseCreditsUsd")) is not None:
        windows.append(amount("Kilo Pass", plan.get("currentPeriodUsageUsd") or 0,
                              base + (plan.get("currentPeriodBonusCreditsUsd") or 0), unit="$",
                              resets_at=plan.get("nextBillingAt") or plan.get("nextRenewalAt")))
    if not windows:
        raise LimitError("Kilo did not report any credits")
    tier = plan.get("tier")
    return report("Kilo", windows, plan=TIERS.get(tier, tier))


def fetch():
    key = setting("KILO_API_KEY") or (read_json(LOGIN).get("kilo") or {}).get("access")
    if not key:
        raise SignInAgain("Run `kilo auth login`")
    return [parse(request(URL, bearer(key)))]


SOURCES = [Source("kilo", "Kilo", "Signed in with `kilo auth login`, or KILO_API_KEY",
                  lambda: bool(setting("KILO_API_KEY")) or LOGIN.is_file(), fetch)]
