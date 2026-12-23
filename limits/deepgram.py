"""Deepgram usage. Deepgram reports no limit or balance. Format from CodexBar (MIT)."""
from urllib.parse import quote

from common import setting

from .common import LimitError, address, amount, key_source, report, request, window


def fetch(key):
    base = address("DEEPGRAM_API_URL", "https://api.deepgram.com/v1")
    headers = {"Authorization": f"Token {key}"}
    project = setting("DEEPGRAM_PROJECT_ID")
    ids = [project] if project else [p["project_id"] for p in request(f"{base}/projects", headers)["projects"]]
    if not ids:
        raise LimitError("Deepgram returned no projects for this key")
    replies = [request(f"{base}/projects/{quote(id, safe='')}/usage/breakdown", headers) for id in ids]
    rows = [row for reply in replies for row in reply["results"]]
    windows = []
    for name, fields, unit in (("Requests", ("requests",), ""), ("Audio", ("hours",), "hours"),
                               ("Billable audio", ("total_hours",), "hours"), ("Agents", ("agent_hours",), "hours"),
                               ("Tokens", ("tokens_in", "tokens_out"), ""), ("Speech", ("tts_characters",), "characters")):
        total = round(sum(row.get(field) or 0 for row in rows for field in fields), 1)
        if total or name == "Requests":
            windows.append(amount(name, total, unit=unit))
    starts, ends = [r["start"] for r in replies if r.get("start")], [r["end"] for r in replies if r.get("end")]
    if starts and ends:
        windows.append(window("Period", money=f"{min(starts)} to {max(ends)}"))
    return [report("Deepgram", windows)]


SOURCES = [key_source("deepgram", "Deepgram", "DEEPGRAM_API_KEY", "A Deepgram API key with Management API access", fetch,
                      optional={"DEEPGRAM_PROJECT_ID": "Project ID, for one project only",
                                "DEEPGRAM_API_URL": "API address"})]
