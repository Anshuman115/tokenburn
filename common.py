"""Settings and small helpers shared by the usage readers and the limit checks."""
import json
import os
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "tokenburn/config.json"


def config():
    """{"limits": [enabled sources], "settings": {NAME: value}}"""
    try:
        return json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return {}


def save_config(value):
    """Settings can hold API keys, so only this user may read the file."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as fh:
        json.dump(value, fh, indent=1)
    tmp.replace(CONFIG)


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


def clean(text, limit=90):
    """Drop icon-font glyphs and emoji prefixes, collapse whitespace."""
    text = re.sub(r"[\ue000-\uf8ff\U000f0000-\U0010ffff\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text
