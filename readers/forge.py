"""Forge. Format from codeburn and agentsview (MIT)."""
import glob
import json
import re
from contextlib import closing

from common import HOME, clean, database, maker, utc

from .common import Reader, prompt_text, row, session


def files():
    return [f"{glob.escape(str(HOME / '.forge'))}/.forge.db"]


def parse(path):
    out = []
    with closing(database(path)) as db:
        for c in db.execute("SELECT * FROM conversations WHERE context IS NOT NULL"):
            rows, cwd, prompt = [], None, ""
            saved = c["updated_at"] or c["created_at"]  # Stands in for a message that carries no time.
            for i, m in enumerate(json.loads(c["context"]).get("messages") or []):
                text = (m.get("message") or {}).get("text") or {}
                content, role = text.get("content") or "", (text.get("role") or "").lower()
                if not cwd and (found := re.search(r"<current_working_directory>(.*?)</current_working_directory>",
                                                   content, re.S)):
                    cwd = found[1].strip()
                if role == "user":
                    prompt = prompt or prompt_text(content)
                usage = m.get("usage") or {}
                used, output, read = ((usage.get(k) or {}).get("actual") or 0
                                      for k in ("prompt_tokens", "completion_tokens", "cached_tokens"))
                if role != "assistant" or not (used or output):
                    continue
                calls = text.get("tool_calls") or []
                stable = next((t["call_id"] for t in calls if t.get("call_id")), i)
                rows.append(row((c["conversation_id"], stable), utc(text.get("timestamp") or saved),
                                maker(text.get("model") or ""), text.get("model"),
                                [max(used - read, 0), output, read, 0], pos=i))
            if rows:
                out.append(session(rows, id=c["conversation_id"], cwd=cwd, title=clean(c["title"]), prompt=prompt))
    return out


READERS = [Reader("Forge", files, parse)]
