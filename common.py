"""Settings and small helpers shared by the usage readers and the limit checks."""
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
HOME = Path.home()
MAKERS = (("claude|opus|sonnet|haiku", "anthropic"), (r"gpt|(^|/)o[134](-|$)", "openai"), ("gemini", "google"),
          ("grok", "xai"), ("deepseek", "deepseek"))
PROVIDERS = {"anthropic": "Claude", "claude-code": "Claude", "openai-codex": "Codex", "codex": "Codex", "openai": "OpenAI",
             "github-copilot": "Copilot", "google-gemini-cli": "Gemini", "google-antigravity": "Antigravity", "google": "Google",
             "commandcode": "Command Code", "opencode": "OpenCode Zen", "opencode-zen": "OpenCode Zen", "opencode-go": "OpenCode Go",
             "bifrost": "Bifrost", "openrouter": "OpenRouter", "deepseek": "DeepSeek", "cline": "Cline", "cline-pass": "ClinePass",
             "amazon-bedrock": "AWS Bedrock", "cursor": "Cursor", "xai": "xAI", "zai": "Z.ai", "unknown": "Unknown provider"}
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "tokenburn/config.json"


def config():
    """{"limits": [enabled sources], "settings": {NAME: value}, "prices": {"Claude: me@example.com": dollars a month}}"""
    try:
        return json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return {}


def save(path, data):
    """Replace a file in one step. Session titles and API keys are private, so only this user may read it."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())
    tmp.replace(path)


def save_config(value):
    save(CONFIG, json.dumps(value, indent=1))


def setting(name, default=None):
    """An API key, or another tool's own folder variable. The menu bar app has no shell variables, so the file comes first."""
    return config().get("settings", {}).get(name) or os.environ.get(name) or default


def folder(name, default):
    """A tool's data folder: its own environment variable, or its default place."""
    return Path(setting(name, default)).expanduser()


def app_support(name):
    """Where a desktop app keeps its data on this system."""
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or HOME / "AppData/Roaming") / name
    if os.uname().sysname == "Darwin":
        return HOME / "Library/Application Support" / name
    return Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / name


# The app cannot write inside itself, so usage data lives outside it. Linux keeps large files out of ~/.config.
DATA = (app_support("tokenburn") if os.name == "nt" or os.uname().sysname == "Darwin" else
        Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "tokenburn")


def epoch(value):
    """Seconds since 1970 from ISO text, seconds, milliseconds, microseconds or nanoseconds. None if there is no time."""
    if value in (None, ""):
        return None
    if isinstance(value, str):
        if not re.fullmatch(r"\d+(\.\d+)?", value):
            return datetime.fromisoformat(value).timestamp()
        value = float(value)
    while value > 1e11:
        value /= 1000
    return value


def utc(text):
    """epoch() for time text that is in UTC but may not say so, as SQLite's CURRENT_TIMESTAMP does not."""
    when = datetime.fromisoformat(text)
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def provider_name(id):
    """What people call a provider. Tools log different ids for the same one, and people name their own gateways."""
    return "LiteLLM" if id.endswith("litellm") else PROVIDERS.get(id, id)


def maker(model, default="unknown"):
    """Who makes a model, for tools that do not log who served it."""
    return next((name for pattern, name in MAKERS if re.search(pattern, model.lower())), default)


def json_lines(path):
    """The JSON objects of a log. A line that is still being written, or was cut off, is skipped."""
    with open(path, "rb") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield entry


def database(path):
    """Open a tool's SQLite file without ever changing it. Rows can be read by column name."""
    # Even a read-only open leaves -wal and -shm files behind, unless SQLite is told that nobody is writing.
    recent = Path(f"{path}-wal")
    mode = "mode=ro" if recent.exists() and recent.stat().st_size else "immutable=1"
    db = sqlite3.connect(f"{Path(path).absolute().as_uri()}?{mode}", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def columns(db, table):
    """The names of a table's columns, or nothing if there is no such table. Tools add tables and columns over time."""
    return {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}


def clean(text, limit=90):
    """Drop icon-font glyphs, emoji and broken characters, collapse whitespace."""
    text = re.sub(r"[\ud800-\udfff\ue000-\uf8ff\U000f0000-\U0010ffff\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text
