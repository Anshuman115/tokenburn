"""ZCode's Z.ai coding plan, with the key ZCode saved. Format from token-monitor (MIT)."""
from common import HOME, folder

from .common import LimitError, SignInAgain, Source, bearer, read_json, request
from .zai import HOSTS, QUOTA, parse


def data_folder():
    return folder("ZCODE_DATA_BASE_DIR", HOME) / ".zcode/v2"


def saved_key():
    """(host, key) of the coding plan ZCode is set to. Newer versions encrypt the key and may leave no plain copy."""
    family = read_json(data_folder() / "setting.json").get("providerFamilyDomain")
    if family not in HOSTS:
        raise SignInAgain("Choose a coding plan in ZCode")
    providers = read_json(data_folder() / "config.json").get("provider") or {}
    entry = providers.get(f"builtin:{family}-coding-plan") or {}
    # ZCode also turns a provider off by itself. Then the key still works.
    signed_out = entry.get("enabled") is False and entry.get("systemDisabledReason") in (None, "", "oauth_provider_inactive")
    key = (entry.get("options") or {}).get("apiKey")
    if signed_out or not key:
        raise LimitError("ZCode has no readable coding plan key. Paste it as ZAI_API_KEY under Z.ai coding plan")
    return HOSTS[family], key


def fetch():
    host, key = saved_key()
    return [parse(request(host + QUOTA, bearer(key)), "ZCode")]


SOURCES = [Source("zcode", "ZCode coding plan", "Signed in with ZCode",
                  lambda: (data_folder() / "config.json").is_file(), fetch)]
