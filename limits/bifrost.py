"""Budgets and rate limits of a Bifrost virtual key. Format from CodexBar and quotio (MIT)."""
import re
from time import time

from common import epoch

from .common import LimitError, address, amount, key_source, report, request, window

SECONDS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "M": 2592000, "Q": 7776000, "Y": 31536000}
NAMES = {"1h": "Hour", "1d": "Day", "1w": "Week", "1M": "Month", "1Q": "Quarter", "1Y": "Year"}


def timing(duration, last_reset):
    """(next reset, seconds) for a length such as "1h30m". Days and longer can follow the calendar.

    The reply does not say if they do, so those have no reset time.
    """
    if not re.fullmatch(r"(\d+(\.\d+)?(ms|[smhdwMQY]))+", duration or ""):
        return None, None
    seconds = sum(float(count) * SECONDS[unit] for count, unit in re.findall(r"([\d.]+)(ms|[smhdwMQY])", duration))
    if not seconds or not last_reset or duration[-1] in "dwMQY":
        return None, seconds or None
    start = epoch(last_reset)
    return start + (max(0, (time() - start) // seconds) + 1) * seconds, seconds


def one_budget(scope, budget):
    limit, mode, length = budget["max_limit"], budget.get("override_mode"), budget.get("reset_duration")
    if mode == "forever" or mode == "cycles" and (budget.get("override_cycles_remaining") or 0) > 0:
        limit += max(0, budget.get("override_amount") or 0)
    if limit <= 0:
        return None
    return amount(scope + NAMES.get(length, budget.get("source_name") or "Budget"), budget.get("current_usage") or 0, limit,
                  None, "$", *timing(length, budget.get("last_reset")))


def one_rate(scope, rate, kind):
    if not rate.get(f"{kind}_max_limit"):
        return None
    return amount(f"{scope}{kind.capitalize()}s", rate.get(f"{kind}_current_usage") or 0, rate[f"{kind}_max_limit"], None,
                  f"{kind}s", *timing(rate.get(f"{kind}_reset_duration"), rate.get(f"{kind}_last_reset")))


def parse(reply):
    scopes = [("", reply)]
    scopes += [(f"{part['provider']}, ", part) for part in reply.get("provider_configs") or []]
    scopes += [(f"{part['model_name']}, ", part) for part in reply.get("model_configs") or []]
    windows = [window("Key", 0, money="Key is inactive")] if reply.get("is_active") is False else []
    for scope, body in scopes:
        windows += [one_budget(scope, budget) for budget in body.get("budgets") or []]
        # rate_limit is a merge of rate_limits, not one more limit.
        for rate in body.get("rate_limits") or [body.get("rate_limit") or {}]:
            windows += [one_rate(scope, rate, "token"), one_rate(scope, rate, "request")]
    windows = [w for w in windows if w]
    if not windows:
        raise LimitError("This Bifrost key has no limits")
    return report("Bifrost", windows, reply.get("virtual_key_name"))


def fetch(key):
    return [parse(request(f"{address('BIFROST_URL')}/api/governance/virtual-keys/quota", {"x-bf-vk": key}))]


SOURCES = [key_source("bifrost", "Bifrost", "BIFROST_API_KEY", "A virtual key for your Bifrost gateway", fetch,
                      also={"BIFROST_URL": "Address"})]
