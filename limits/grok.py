"""Grok Build. Format from CodexBar, TokenTracker and codeburn (MIT)."""
from time import time
from urllib.parse import urlsplit

from common import epoch, folder

from .common import (
    LimitError,
    SignInAgain,
    Source,
    amount,
    bearer,
    number,
    optional,
    read_json,
    report,
    request,
    window,
)

PROXY = "https://cli-chat-proxy.grok.com/v1"
RESETS = "https://grok.com/prod_mc_billing.ConsumerUiSvc/GetRemainingResets"


def auth_file():
    return folder("GROK_HOME", "~/.grok") / "auth.json"


def login(saved):
    """The file has one login for each address. The current one is from auth.x.ai, the older one from a /sign-in page.

    Other addresses are other companies: the Grok CLI can also hold a Cursor login, which must not go to xAI.
    """
    def host(address):
        return urlsplit(saved[address].get("oidc_issuer") or address.split("::")[0]).hostname or ""

    ours = [address for address in saved if f".{host(address)}".endswith((".x.ai", ".grok.com")) and saved[address].get("key")]
    logins = [saved[address] for address in sorted(ours, key=lambda address: host(address) != "auth.x.ai")]
    if not logins:
        raise SignInAgain("Run `grok login`")
    if (expires := epoch(logins[0].get("expires_at"))) and expires <= time():
        raise SignInAgain("The Grok login has expired. Run `grok login`")
    return logins[0]


def percent_used(config):
    if config.get("creditUsagePercent") is not None:
        return config["creditUsagePercent"]
    cap, spent = (number((config.get(key) or {}).get("val")) for key in ("onDemandCap", "onDemandUsed"))
    if cap and spent is not None:
        return spent / cap * 100
    if not config.get("currentPeriod"):
        return None
    # Grok leaves the percentage out while nothing is used. The products are parts of the one shared allowance.
    return sum(product.get("usagePercent") or 0 for product in config.get("productUsage") or [])


def parse(reply, plan="", account="", resets=()):
    config = reply["config"]
    period = config.get("currentPeriod") or {"start": config.get("billingPeriodStart"), "end": config.get("billingPeriodEnd")}
    start, end = epoch(period.get("start")), epoch(period.get("end"))
    duration = end - start if start and end else None
    days = round(duration / 86400) if duration else 0
    name = "Week" if days == 7 else "Month" if 28 <= days <= 31 else "Credits"
    used = percent_used(config)
    if used is None:
        raise LimitError("Grok's answer was not in a known form")
    windows = [window(name, 1 - used / 100, end, duration)]
    if cents := number((config.get("prepaidBalance") or {}).get("val")):
        windows.append(amount("Prepaid credits", left=cents / 100, unit="$"))
    return report("Grok", windows, account, plan or reply.get("subscriptionTier"), "xai", resets)


def varint(data, i):
    """(value, position after it) of a protobuf number."""
    value = 0
    for shift, byte in enumerate(data[i:]):
        value |= (byte & 0x7F) << 7 * shift
        if byte < 0x80:
            return value, i + shift + 1
    raise ValueError("The message was cut off")


def fields(data):
    """(number, value) of each protobuf field: an int for a varint, bytes for all others."""
    i = 0
    while i < len(data):
        key, i = varint(data, i)
        kind = key & 7
        if kind == 0:
            value, i = varint(data, i)
        else:
            size, i = varint(data, i) if kind == 2 else ({1: 8, 5: 4}[kind], i)
            value, i = data[i:i + size], i + size
        yield key >> 3, value


def reset_expiries(body, now):
    """When each unused reset runs out. body is a gRPC-web reply: frames of one flag byte, a length and a message."""
    expiries, i = [], 0
    while i < len(body):
        flags, size = body[i], int.from_bytes(body[i + 1:i + 5], "big")
        message, i = body[i + 5:i + 5 + size], i + 5 + size
        if flags & 0x80:  # Trailers, not a message.
            continue
        for key, value in fields(message):
            if key == 10:
                expires = dict(fields(dict(fields(value)).get(30, b""))).get(1, 0)
                if expires > now:
                    expiries.append(expires)
    return expiries


def saved_resets(key):
    """Only lists them, and uses none. No failure here, not even a rate limit, may hide the weekly limit."""
    headers = {**bearer(key), "Accept": "*/*", "Content-Type": "application/grpc-web+proto", "x-grpc-web": "1",
               "x-user-agent": "connect-es/2.1.1", "Origin": "https://grok.com", "Referer": "https://grok.com/?_s=usage"}
    empty_message = bytes(5)
    try:
        return request(RESETS, headers, empty_message, timeout=5, read=lambda reply: reset_expiries(reply.read(), time()))
    except LimitError:
        return []


def fetch():
    saved = login(read_json(auth_file()))
    headers = {**bearer(saved["key"]), "x-xai-token-auth": "xai-grok-cli"}
    billing = request(f"{PROXY}/billing?format=credits", headers)
    plan = optional(f"{PROXY}/settings", headers).get("subscription_tier_display")
    return [parse(billing, plan, saved.get("email"), saved_resets(saved["key"]))]


SOURCES = [Source("grok", "Grok", "Signed in with `grok login`", lambda: auth_file().is_file(), fetch)]
