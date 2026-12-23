"""Cosmic AI tokens of one project. Format from CodexBar (MIT)."""
import re
from urllib.parse import quote

from common import setting

from .common import LimitError, amount, bearer, key_source, report, request


def count(value):
    """Some limits are text, such as "1.5M" or "500k". "unlimited" is None."""
    if not isinstance(value, str):
        return value
    found = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([km]?)", value.strip().lower())
    return float(found[1]) * {"": 1, "k": 1e3, "m": 1e6}[found[2]] if found else None


def fetch(token):
    data = request(f"https://dapi.cosmicjs.com/v3/projects/usage?project_id={quote(setting('COSMIC_PROJECT_ID'), safe='')}",
                   {**bearer(token), "Origin": "https://app.cosmicjs.com"})
    usage, limits = data["usage"]["ai"], data["plan_info"]["ai_tokens"]
    windows = [amount(name, usage[used], count(limits.get(limit)), unit="tokens") for name, used, limit in (
        ("Input", "input_tokens", "max_input"), ("Output", "output_tokens", "max_output")) if usage.get(used) is not None]
    if not windows:
        raise LimitError("Cosmic AI did not report AI token usage")
    return [report("Cosmic AI", windows)]


SOURCES = [key_source("cosmic", "Cosmic AI", "COSMIC_TOKEN", "A Personal Access Token from app.cosmicjs.com", fetch,
                      also={"COSMIC_PROJECT_ID": "Project ID"})]
