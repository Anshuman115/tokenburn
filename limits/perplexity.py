"""Perplexity credits. Format from CodexBar (MIT)."""
from time import time

from .common import BROWSER, LimitError, amount, cookie, key_source, report, request

SITE = "https://www.perplexity.ai"


def parse(reply):
    """One credit is one cent. The reply says how much was used, but not of which kind."""
    def granted(kind):
        return sum(grant["amount_cents"] for grant in reply["credit_grants"]
                   if grant["type"] == kind and (grant.get("expires_at_ts") or time() + 1) > time())

    recurring, spent = granted("recurring"), reply["total_usage_cents"]
    bought = max(granted("purchased"), reply.get("current_period_purchased_cents") or 0)
    windows, own_left = [], 0
    # Perplexity spends the monthly credits first, then the bought ones, then the bonus ones.
    for name, size, resets_at in (("Month", recurring, reply.get("renewal_date_ts")), ("Purchased credits", bought, None),
                                  ("Bonus credits", granted("promotional"), None)):
        used = min(spent, size)
        spent -= used
        own_left += size - used
        if size:
            windows.append(amount(name, used, size, unit="credits", resets_at=resets_at))
    drawn = reply.get("org_pool_draws_cents")
    if drawn is not None or reply.get("org_user_cap_cents") is not None:
        # balance_cents is the person's own credits and the organisation's together.
        left = 0 if reply.get("is_org_pool_depleted") else max(0, reply["balance_cents"] - own_left)
        windows.append(amount("Organization credits", drawn or 0, left=left, unit="credits"))
    if not windows:
        raise LimitError("This Perplexity account has no credits")
    plan = "" if not recurring else "Pro" if recurring < 5000 else "Max"
    return report("Perplexity", windows, plan=plan, logs="perplexity")


def fetch(value):
    headers = {**cookie(value), "Origin": SITE, "Referer": f"{SITE}/account/usage", "User-Agent": BROWSER}
    return [parse(request(f"{SITE}/rest/billing/credits?version=2.18&source=default", headers))]


SOURCES = [key_source("perplexity", "Perplexity", "PERPLEXITY_COOKIE",
                      "The Cookie header of a request on perplexity.ai/account/usage", fetch)]
