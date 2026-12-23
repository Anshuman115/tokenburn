"""ElevenLabs credits and voice slots. Format from CodexBar (MIT)."""
from common import setting

from .common import Source, address, amount, needs, report, request


def key():
    return setting("ELEVENLABS_API_KEY") or setting("XI_API_KEY")  # The second is the older name.


def fetch():
    base = address("ELEVENLABS_API_URL", "https://api.elevenlabs.io").removesuffix("/v1")
    data = request(f"{base}/v1/user/subscription", {"xi-api-key": key()})
    windows = [amount("Credits", data["character_count"], data["character_limit"], unit="credits",
                      resets_at=data.get("next_character_count_reset_unix"))]
    for name, used, limit in (("Voice slots", "voice_slots_used", "voice_limit"),
                              ("Professional voices", "professional_voice_slots_used", "professional_voice_limit")):
        if data.get(used) is not None and data.get(limit):
            windows.append(amount(name, data[used], data[limit]))
    plan, status = (data.get("tier") or "").replace("_", " ").title(), data.get("status") or "active"
    return [report("ElevenLabs", windows, plan=plan if status == "active" else f"{plan} ({status})".strip())]


SOURCES = [Source("elevenlabs", "ElevenLabs",
                  needs("ELEVENLABS_API_KEY", "An ElevenLabs API key with the user_read permission",
                        optional={"ELEVENLABS_API_URL": "API address"}),
                  lambda: bool(key()), fetch)]
