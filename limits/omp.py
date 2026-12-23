"""Every account signed in to Oh My Pi. omp keeps the logins and asks the providers itself."""
import json
import os
import subprocess

from common import HOME, epoch

from .common import LimitError, Source, program, report, window

NAMES = {"anthropic": "Claude", "openai-codex": "Codex", "github-copilot": "Copilot", "google-gemini-cli": "Gemini",
         "google-antigravity": "Antigravity"}
WINDOWS = {"5h": "5 hours", "7d": "Week", "30d": "Month"}


def one(limit):
    span, amount = limit.get("window") or {}, limit["amount"]
    name, unit = limit["label"], amount.get("unit")
    if unit == "percent":
        name = WINDOWS.get(span.get("id"), name)
        if tier := limit["scope"].get("tier"):
            name = f"{name}, {tier.capitalize()}"
    money = None
    if unit == "usd" and "limit" in amount:
        money = f"${amount.get('used', 0):,.0f} of ${amount['limit']:,.0f}"
    used = amount.get("usedFraction")
    left = amount.get("remainingFraction", None if used is None else 1 - used)
    return window(name, left, span.get("resetsAt"), (span.get("durationMs") or 0) / 1000 or None, money)


def ask(profile):
    environment = {**os.environ, "OMP_PROFILE": profile} if profile else None
    reply = subprocess.run([program("omp"), "usage", "--json"], capture_output=True, text=True, timeout=60, cwd=HOME, env=environment)
    if reply.returncode:
        raise LimitError(f"omp could not read its limits{f' for profile {profile}' if profile else ''}")
    return json.loads(reply.stdout)["reports"]


def fetch():
    profiles = [None, *sorted(path.parent.name for path in HOME.glob(".omp/profiles/*/agent"))]
    return reports([r for profile in profiles for r in ask(profile)])


def reports(replies):
    out = []
    for r in replies:
        meta, provider = r.get("metadata") or {}, r["provider"]
        # A limit of 0 is a feature the plan does not have, such as Codex credits.
        windows = [one(x) for x in r["limits"] if x["amount"].get("limit") != 0]
        if "5h" in meta.get("inactiveSharedGates", []):
            windows.insert(0, window(WINDOWS["5h"], 1))
        resets = [c.get("expiresAt") for c in (r.get("resetCredits") or {}).get("credits", [])
                  if c.get("status") == "available" and c.get("usable", True)]
        plan = meta.get("subscriptionPlan") or meta.get("planType") or ""
        name = "LiteLLM" if provider.endswith("litellm") else NAMES.get(provider, provider)  # People name their own gateways.
        out.append(report(name, windows, meta.get("email"), plan.replace("_", " ").capitalize(),
                          provider, resets, epoch(r.get("fetchedAt"))))
    return out


SOURCES = [Source("omp", "Oh My Pi accounts", "Signed in with omp", lambda: bool(program("omp")), fetch)]
