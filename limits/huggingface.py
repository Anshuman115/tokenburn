"""Hugging Face inference spend and ZeroGPU time. Format from CodexBar (MIT)."""
from datetime import datetime, timezone
from pathlib import Path

from common import HOME, folder, setting

from .common import SignInAgain, Source, amount, bearer, needs, optional, report, request, window

API = "https://huggingface.co/api"


def token_file():
    """Where `hf auth login` puts the token."""
    if path := setting("HF_TOKEN_PATH"):
        return Path(path).expanduser()
    return folder("HF_HOME", folder("XDG_CACHE_HOME", HOME / ".cache") / "huggingface") / "token"


def saved_key():
    if key := setting("HF_TOKEN") or setting("HUGGING_FACE_HUB_TOKEN"):
        return key
    try:
        return token_file().read_text().strip()
    except FileNotFoundError:
        raise SignInAgain("Set HF_TOKEN or run `hf auth login`") from None


def parse(usage, gpu, who):
    spend = usage["usage"]["inferenceProviders"]
    billable = max(0, spend["usedNanoUsd"] - spend["includedNanoUsd"]) / 1e9
    windows = [amount("Month", billable, (spend.get("limitNanoUsd") or 0) / 1e9, unit="$")]
    if gpu.get("base"):  # base is the day's seconds of GPU time. current is what is left of it, not what is used.
        windows.append(window("ZeroGPU", gpu["current"] / gpu["base"], gpu.get("resetsAt"),
                              money=f"{gpu['current'] / 60:,.1f} of {gpu['base'] / 60:,.1f} min left"))
    plan = "" if "isPro" not in who else "PRO" if who["isPro"] else "Free"
    return report("Hugging Face", windows, who.get("name"), plan, "huggingface")


def fetch():
    login, now = bearer(saved_key()), datetime.now(timezone.utc)
    start = int(now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())
    return [parse(request(f"{API}/settings/billing/usage-v2?startDate={start}&endDate={int(now.timestamp())}", login),
                  optional(f"{API}/spaces/zero-gpu/quota", login, timeout=5), optional(f"{API}/whoami-v2", login, timeout=5))]


SOURCES = [Source("huggingface", "Hugging Face",
                  needs("HF_TOKEN", "A token with billing read access from huggingface.co/settings/tokens, or `hf auth login`"),
                  lambda: bool(setting("HF_TOKEN") or setting("HUGGING_FACE_HUB_TOKEN")) or token_file().is_file(), fetch)]
