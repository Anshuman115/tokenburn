"""Every subscription tokenburn can check. Add a module here with a SOURCES list and it is picked up.
A module without one is a helper.

omp keeps its own logins and is always asked if it is installed. Every other source is asked only after the person
turns it on, because that sends a saved login to its provider.
"""
import importlib
import json
import pkgutil
import time
from concurrent.futures import ThreadPoolExecutor

from common import DATA, config, save, save_config, setting

from . import history
from .common import LimitError, RateLimited

SOURCES = {source.id: source
           for module in pkgutil.iter_modules(__path__) if module.name != "common"
           for source in getattr(importlib.import_module(f"{__name__}.{module.name}"), "SOURCES", ())}
CACHE = DATA / "limits.json"
HISTORY = "limits.db"
FRESH = 300  # Seconds before a failed check is tried again. Doubles each time.
OLD = 1800  # Seconds until an answer that should have been replaced is shown as old.


def enabled():
    return [s for s in SOURCES.values() if (s.found() if s.id == "omp" else s.id in config().get("limits", []))]


def check(source, old, now):
    """Ask one provider, unless the last answer is fresh or the provider asked for a pause. Keeps the last good answer."""
    if now < old.get("next", 0):
        return old
    try:
        return {"reports": source.fetch(), "error": None, "failures": 0, "next": now + source.every}
    except Exception as error:  # One provider's change must not hide the limits of all the others.
        failures = old.get("failures", 0) + 1
        wait = max(error.wait or 0 if isinstance(error, RateLimited) else 0, min(FRESH * 2 ** (failures - 1), 3600))
        text = str(error) if isinstance(error, LimitError) else f"The answer was not in a known form ({type(error).__name__})"
        return {"reports": old.get("reports", []), "error": text, "failures": failures, "next": now + wait}


def load_cache():
    try:
        return json.loads(CACHE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_cache(answers):
    save(CACHE, json.dumps(answers))


def renewed(window, now):
    """A limit is full again once its reset has passed, even if the last answer is from before that."""
    if window["left"] is None or window["money"] or not window["resetsAt"] or window["resetsAt"] > now:
        return window
    return {**window, "left": 1, "resetsAt": None}


def aged(report, source, error, now):
    """Marks an answer that is too old to pass for the current one, and says why there is no newer one."""
    stale = now - report["fetchedAt"] > max(OLD, 2 * source.every)
    return {**report, "stale": stale, "problem": (report.get("problem") or error or "") if stale else ""}


def read(now=None, force=False):
    """Returns (reports, problems). A manual refresh asks again early, but never during a pause a provider asked for."""
    now = now or time.time()
    cache = load_cache()
    if force:
        cache = {id: old if old["failures"] or SOURCES[id].every > FRESH else {**old, "next": 0}
                 for id, old in cache.items() if id in SOURCES}
    sources = enabled()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda s: check(s, cache.get(s.id, {}), now), sources))
    save_cache({s.id: a for s, a in zip(sources, answers)})
    history.record(DATA / HISTORY, [r for a in answers for r in a["reports"]])
    reports, seen = [], set()
    for source, answer in sorted(zip(sources, answers), key=lambda pair: pair[0].id != "omp"):
        # omp and the provider's own tool can hold the same login. Within one source, the same email twice is two plans.
        new = [r for r in answer["reports"] if not r["account"] or (r["provider"], r["account"]) not in seen]
        seen |= {(r["provider"], r["account"]) for r in new}
        reports += [aged(r, source, answer["error"], now) for r in new]
    reports = [{**r, "windows": [renewed(w, now) for w in r["windows"]]} for r in reports]
    reports.sort(key=lambda r: (r["provider"].lower(), r["account"]))
    return reports, [{"name": s.name, "text": a["error"]} for s, a in zip(sources, answers) if a["error"]]


def listing():
    """For the settings window: what can be checked, what is signed in here and what is on."""
    on = {s.id for s in enabled()}
    out = []
    for s in SOURCES.values():
        login = {"help": s.login, "settings": []} if isinstance(s.login, str) else s.login
        fields = [{**field, "value": None if field["secret"] else setting(field["name"])} for field in login["settings"]]
        out.append({"id": s.id, "name": s.name, "found": bool(s.found()), "on": s.id in on, "help": login["help"],
                    "settings": fields})
    return sorted(out, key=lambda s: (not s["on"], not s["found"], s["name"].lower()))


def turn(id, on):
    if id not in SOURCES:
        raise SystemExit(f"Unknown source: {id}")
    value = config()
    value["limits"] = sorted({*value.get("limits", []), id} if on else {*value.get("limits", [])} - {id})
    save_config(value)
    save_cache({other: old for other, old in load_cache().items() if other != id})  # A new key must be tried at once.
