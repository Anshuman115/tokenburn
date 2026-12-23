"""Every subscription tokenburn can check. Add a module here with a SOURCES list and it is picked up.

omp keeps its own logins and is always asked if it is installed. Every other source is asked only after the person
turns it on, because that sends a saved login to its provider.
"""
import importlib
import json
import pkgutil
import time
from concurrent.futures import ThreadPoolExecutor

from common import DATA, config, save_config
from .common import LimitError, RateLimited

SOURCES = {source.id: source
           for module in pkgutil.iter_modules(__path__) if module.name != "common"
           for source in importlib.import_module(f"{__name__}.{module.name}").SOURCES}
CACHE = DATA / "limits.json"
FRESH = 300  # Seconds. Claude allows about 30 checks an hour for each account, shared by all tools.


def enabled():
    return [s for s in SOURCES.values() if (s.found() if s.id == "omp" else s.id in config().get("limits", []))]


def check(source, old, now):
    """Ask one provider, unless the last answer is fresh or the provider asked for a pause. Keeps the last good answer."""
    if now < old.get("next", 0):
        return old
    try:
        return {"reports": source.fetch(), "error": None, "failures": 0, "next": now + FRESH}
    except Exception as error:  # One provider's change must not hide the limits of all the others.
        failures = old.get("failures", 0) + 1
        wait = max(error.wait or 0 if isinstance(error, RateLimited) else 0, min(FRESH * 2 ** (failures - 1), 3600))
        text = str(error) if isinstance(error, LimitError) else f"The answer was not in a known form ({type(error).__name__})"
        return {"reports": old.get("reports", []), "error": text, "failures": failures, "next": now + wait}


def read(now=None, force=False):
    """Returns (reports, problems). A manual refresh asks again early, but never during a pause a provider asked for."""
    now = now or time.time()
    try:
        cache = json.loads(CACHE.read_text())
    except (FileNotFoundError, ValueError):
        cache = {}
    if force:
        cache = {id: old if old["failures"] else {**old, "next": 0} for id, old in cache.items()}
    sources = enabled()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda s: check(s, cache.get(s.id, {}), now), sources))
    DATA.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps({s.id: a for s, a in zip(sources, answers)}))
    tmp.replace(CACHE)
    reports, seen = [], set()
    for source, answer in sorted(zip(sources, answers), key=lambda pair: pair[0].id != "omp"):
        for r in answer["reports"]:
            key = r["provider"], r["account"]
            if key not in seen or not r["account"]:  # omp and another login can name the same account.
                seen.add(key)
                reports.append(r)
    return reports, [{"name": s.name, "text": a["error"]} for s, a in zip(sources, answers) if a["error"]]


def listing():
    """For the settings window: what can be checked, what is signed in here and what is on."""
    on = {s.id for s in enabled()}
    out = []
    for s in SOURCES.values():
        login = {"setting": None, "help": s.login} if isinstance(s.login, str) else s.login
        out.append({"id": s.id, "name": s.name, "found": bool(s.found()), "on": s.id in on, **login})
    return sorted(out, key=lambda s: (not s["on"], not s["found"], s["name"].lower()))


def turn(id, on):
    if id not in SOURCES:
        raise SystemExit(f"Unknown source: {id}")
    value = config()
    value["limits"] = sorted({*value.get("limits", []), id} if on else {*value.get("limits", [])} - {id})
    save_config(value)
