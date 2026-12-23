"""LongCat token quota and fuel packs. Format from CodexBar (MIT)."""
from common import epoch

from .common import (
    BROWSER,
    LimitError,
    SignInAgain,
    amount,
    cookie,
    key_source,
    number,
    optional,
    read_reply,
    report,
    request,
)

SITE = "https://longcat.chat"


def data_of(reply):
    """LongCat answers with HTTP 200 and puts its errors in the body."""
    body = read_reply(reply)
    code = number(body.get("code")) or 0
    if code in (401, 403):
        raise SignInAgain("Paste a new LongCat cookie")
    if code not in (0, 200):
        raise LimitError(f"LongCat answered with code {code:g}")
    return body.get("data", body) or {}


def quota(lot, usage):
    """lot is the pack in use. usage is the older reply, for accounts without one."""
    if lot:
        return amount("Quota", number(lot.get("consumedToken")) or 0, number(lot["totalToken"]), unit="tokens")
    usage = usage.get("usage") or usage
    return amount("Quota", number(usage.get("usedToken")), number(usage["totalToken"]), number(usage.get("availableToken")),
                  unit="tokens")


def fuel_packs(reply):
    total = number(reply.get("totalQuota"))
    if not total:
        return None
    packs = reply.get("list") or []
    known = [left for pack in packs if (left := number(pack.get("availableToken"))) is not None]
    ends = [epoch(pack["expireTime"]) for pack in packs if pack.get("expireTime")]
    # Without a figure for any pack, nothing is known to be spent.
    return amount("Fuel packs", limit=total, left=sum(known) if known else total, unit="tokens",
                  resets_at=min(ends, default=None))


def fetch(value):
    headers = {**cookie(value), "Origin": SITE, "Referer": f"{SITE}/platform/usage", "User-Agent": BROWSER}
    account = request(f"{SITE}/api/v1/user-current", headers, read=data_of)
    summary = optional(f"{SITE}/api/pay/quota/metering/token-packs/summary", headers, {}, read=data_of)
    lot = summary.get("currentLot") or {}
    if lot.get("status") != "ACTIVE" or not number(lot.get("totalToken")):
        lot = None
    usage = None if lot else request(f"{SITE}/api/lc-platform/v1/tokenUsage", headers, read=data_of)
    fuel = fuel_packs(optional(f"{SITE}/api/lc-platform/v1/pending-fuel-packages", headers, read=data_of))
    return [report("LongCat", [w for w in (quota(lot, usage), fuel) if w], account.get("name") or account.get("nickName"))]


SOURCES = [key_source("longcat", "LongCat", "LONGCAT_COOKIE", "The Cookie header of a signed-in longcat.chat request", fetch)]
