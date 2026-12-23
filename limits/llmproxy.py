"""Requests, spend and upstream quotas of an LLM Proxy gateway. Format from CodexBar and quotio (MIT)."""
from time import time

from common import epoch

from .common import LimitError, address, bearer, key_source, report, request, window


def lowest(groups):
    """The upstream quota that runs out first."""
    group = min(groups, key=lambda group: group["remaining_percent"])
    reset = epoch(group.get("reset_time"))
    return window("Lowest upstream quota", group["remaining_percent"] / 100, reset if reset and reset > time() else None)


def parse(reply):
    providers, summary = list(reply["providers"].values()), reply.get("summary") or {}
    groups = []
    for provider in providers:
        found = provider.get("quota_groups") or {}
        groups += found.values() if isinstance(found, dict) else found
    groups = [group for group in groups if group.get("remaining_percent") is not None]
    windows = [lowest(groups)] if groups else []

    def total(key, values):
        """The gateway's own total, or the sum of what the providers report."""
        known = [value for value in values if value is not None]
        return summary[key] if summary.get(key) is not None else sum(known) if known else None

    requests = total("total_requests", (p.get("total_requests") for p in providers))
    tokens = total("total_tokens", ((p.get("tokens") or {}).get(kind) for p in providers
                                    for kind in ("input_cached", "input_uncached", "output")))
    # Providers whose price the gateway does not know report a cost of zero.
    cost = total("approx_cost", (p.get("approx_cost") or None for p in providers))
    if requests is not None:
        windows.append(window("Requests", money=f"{requests:,.0f} requests"))
    if tokens is not None:
        windows.append(window("Tokens", money=f"{tokens:,.0f} tokens"))
    if cost is not None:
        windows.append(window("Spend", money=f"about ${cost:,.2f}"))
    if not windows:
        raise LimitError("LLM Proxy sent no usage")
    return report("LLM Proxy", windows)


def fetch(key):
    return [parse(request(f"{address('LLMPROXY_URL').removesuffix('/v1')}/v1/quota-stats", bearer(key)))]


SOURCES = [key_source("llmproxy", "LLM Proxy", "LLMPROXY_API_KEY", "A key for your LLM Proxy gateway", fetch,
                      also={"LLMPROXY_URL": "Address"})]
