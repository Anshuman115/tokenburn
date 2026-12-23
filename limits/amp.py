"""Amp. Format from tokscale and CodexBar (MIT)."""
import re
from time import time

from common import HOME, setting, utc

from .common import LimitError, SignInAgain, Source, amount, bearer, number, read_json, report, request, window

LOGIN = HOME / ".local/share/amp/secrets.json"
AMOUNT = r"([\d,]+(?:\.\d+)?)"


def renewal(line, now):
    """The end of "period 2026-01-01 to 2026-02-01", or of "renewal in 3 days"."""
    if found := re.search(r"period \S+ to (\d{4}-\d\d-\d\d)", line):
        return utc(found[1])
    if found := re.search(r"renewal in (\d+) (day|month)", line):
        return now + int(found[1]) * (86400 if found[2] == "day" else 30 * 86400)
    return None


def limits(line, now):
    """The windows one line tells about."""
    if " Tier:" in line:
        resets, windows = renewal(line, now), []
        if found := re.search(rf"agent usage \${AMOUNT} of \${AMOUNT}", line):
            windows.append(amount("Agent", left=number(found[1]), limit=number(found[2]), unit="$", resets_at=resets))
        if found := re.search(rf"orb usage {AMOUNT}h of {AMOUNT}h", line):
            windows.append(amount("Orb", left=number(found[1]), limit=number(found[2]), unit="hours", resets_at=resets))
        return windows
    if found := re.search(r": ([\d.]+)% other usage and ([\d.]+)% orb usage", line):
        resets = renewal(line, now)
        return [window("Agent", float(found[1]) / 100, resets), window("Orb", float(found[2]) / 100, resets)]
    if found := re.match(rf"Amp Free: \$?{AMOUNT}/\$?{AMOUNT} remaining(?:.*?\+\$?{AMOUNT}/hour)?", line):
        left, limit, hourly = map(number, found.groups())
        full = now + (limit - left) / hourly * 3600 if hourly and left < limit else None
        return [amount("Free", left=left, limit=limit, unit="$", resets_at=full)]
    if found := re.match(r"Amp Free: ([\d.]+)% remaining", line):
        return [window("Free", float(found[1]) / 100, duration=86400)]
    if found := re.match(rf"(Individual credits|Workspace .+?): (-?)\$?{AMOUNT} remaining", line):
        name = "Credits" if found[1] == "Individual credits" else found[1]
        return [amount(name, left=number(found[2] + found[3]), unit="$")]
    if found := re.match(r"(Workspace .+?): usage paid by your enterprise", line):
        return [window(found[1], money="Paid by your enterprise")]
    return []


def parse(text, now):
    """Amp gives no numbers, only the sentences `amp usage` prints."""
    lines = [line.strip() for line in text.replace("**", "").splitlines()]
    windows = [w for line in lines for w in limits(line, now)]
    if not windows:
        raise LimitError("Amp's answer was not in a known form")
    text = "\n".join(lines)
    account = re.search(r"^Signed in as ([^\s(]+)", text, re.M)
    plan = (re.search(r"^Amp (.+?) (?:Tier|Subscription):", text, re.M) or re.search(r"^Subscription (.+?):", text, re.M)
            or re.search(r"^Amp (Free):", text, re.M))
    return report("Amp", windows, account[1] if account else "", plan[1] if plan else "")


def fetch():
    key = setting("AMP_API_KEY") or read_json(LOGIN).get("apiKey@https://ampcode.com/")
    if not key:
        raise SignInAgain("Run `amp login`, or set AMP_API_KEY")
    reply = request("https://ampcode.com/api/internal", bearer(key), {"method": "userDisplayBalanceInfo", "params": {}})
    if not reply.get("ok"):
        if (reply.get("error") or {}).get("code") == "auth-required":
            raise SignInAgain("Amp refused the key. Run `amp login`, or set a new AMP_API_KEY")
        raise LimitError("Amp could not report usage")
    return [parse(reply["result"]["displayText"], time())]


SOURCES = [Source("amp", "Amp", "Signed in with `amp login`, or AMP_API_KEY",
                  lambda: bool(setting("AMP_API_KEY")) or LOGIN.is_file(), fetch)]
