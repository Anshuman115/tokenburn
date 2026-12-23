"""CodeRabbit, asked through its CLI. Format from CodexBar (MIT)."""
import os
import re
import subprocess

from common import HOME

from .common import LimitError, SignInAgain, Source, program, report, window

SIGNED_OUT = ("not authenticated", "please log in", "auth login", "authentication required", "unauthorized",
              "no session found")


def parse(text):
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    fields = {}
    for line in text.splitlines():
        label, colon, value = line.partition(":")
        if colon and value.strip():
            fields.setdefault(label.strip().lower(), value.strip())
    if not fields.keys() & {"your reviews", "usage billing", "period resets"}:
        if any(marker in text.lower() for marker in SIGNED_OUT):
            raise SignInAgain("Run `coderabbit auth login`")
        raise LimitError("CodeRabbit's answer was not in a known form")
    # CodeRabbit gives counts and words but no limit, so there is no share to show.
    parts = [f"{fields['your reviews']} reviews"] if "your reviews" in fields else []
    parts += [fields["usage billing"]] if "usage billing" in fields else []
    parts += [f"resets {fields['period resets']}"] if "period resets" in fields else []
    return report("CodeRabbit", [window("Reviews", money=", ".join(parts))], fields.get("user"), fields.get("plan"))


def fetch():
    reply = subprocess.run([program("coderabbit"), "usage"], capture_output=True, text=True, timeout=15, cwd=HOME,
                           stdin=subprocess.DEVNULL,
                           env={**os.environ, "NO_COLOR": "1", "CODERABBIT_CLI_DISABLE_AUTO_UPDATE": "true"})
    return [parse(f"{reply.stdout}\n{reply.stderr}")]


SOURCES = [Source("coderabbit", "CodeRabbit", "Signed in with `coderabbit auth login`", lambda: bool(program("coderabbit")), fetch)]
