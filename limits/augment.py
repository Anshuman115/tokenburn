"""Augment, asked through its auggie CLI. Format from CodexBar (MIT)."""
import os
import re
import subprocess
from datetime import datetime

from common import HOME

from .common import LimitError, SignInAgain, Source, amount, number, program, report


def parse(text):
    """Older versions print "11,657 remaining · 953,170 / 964,827 credits used", newer ones only the plan's credits."""
    if "Authentication failed" in text or "auggie login" in text:
        raise SignInAgain("Run `auggie login`")
    left = re.search(r"([\d,]+)\s+(?:credits\s+)?remaining\b", text)
    limit = re.search(r"/\s*([\d,]+)\s+credits used", text) or re.search(r"([\d,]+)\s+credits\s*/\s*month", text)
    if not left or not limit:
        raise LimitError("auggie's answer was not in a known form")
    ends = re.search(r"\(ends (\d+/\d+/\d{4})\)", text)
    plan = re.search(r"\b(\w+) Plan\b", text)
    month = amount("Month", limit=number(limit[1]), left=number(left[1]), unit="credits",
                   resets_at=datetime.strptime(ends[1], "%m/%d/%Y").timestamp() if ends else None)
    return report("Augment", [month], plan=plan[1] if plan else "")


def fetch():
    reply = subprocess.run([program("auggie"), "account", "status"], capture_output=True, text=True, timeout=15, cwd=HOME,
                           stdin=subprocess.DEVNULL, env={**os.environ, "NO_COLOR": "1"})
    return [parse(reply.stdout or reply.stderr)]


SOURCES = [Source("augment", "Augment", "Signed in with `auggie login`", lambda: bool(program("auggie")), fetch)]
