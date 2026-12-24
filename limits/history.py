"""How much of each limit was left over time. Only changes are kept, so the file stays small.

omp has kept its own record for longer, so that is copied in once, when the file is made.
"""
import re
import sqlite3
from contextlib import closing
from itertools import groupby

from common import columns, database, provider_name
from readers.omp import homes

READINGS = """create table if not exists readings (provider text, account text, plan text, name text, at real, remaining real,
              resets_at real, primary key (provider, account, plan, name, at)) without rowid"""
JITTER = 600  # Seconds. Some providers give a slightly different reset time in each answer.
OMP_NAMES = ((r"5.hours?", "5 hours"), (r"7 days?|weekly", "Week"), (r"30 days|monthly", "Month"))
OMP_COLUMNS = {"provider", "account_key", "email", "label", "window_label", "recorded_at", "used_fraction", "resets_at"}


def opened(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    if not db.execute("pragma user_version").fetchone()[0]:
        with db:
            db.execute("begin immediate")
            db.execute(READINGS)
            for reading in sorted((r for home in homes() for r in from_omp(home / "agent.db")), key=lambda r: r[4]):
                add(db, *reading)
            db.execute("pragma user_version = 1")
    return db


def from_omp(path):
    """An email that has had several logins at one provider is left out: omp does not say which plan each one was."""
    if not path.exists():
        return
    with closing(database(path)) as db:
        if not columns(db, "usage_history") >= OMP_COLUMNS:
            return
        for r in db.execute("""select * from usage_history where used_fraction is not null and (provider, ifnull(email, '')) in
                (select provider, ifnull(email, '') from usage_history group by 1, 2 having count(distinct account_key) = 1)"""):
            name = next((ours for theirs, ours in OMP_NAMES if re.fullmatch(theirs, r["window_label"] or "", re.I)), r["label"])
            if name != r["label"] and (model := re.search(r"\((.+)\)$", r["label"])):
                name = f"{name}, {model[1].capitalize()}"
            yield (provider_name(r["provider"]), r["email"] or "", "", name, r["recorded_at"] / 1000,
                   max(0, min(1, 1 - r["used_fraction"])), r["resets_at"] and r["resets_at"] / 1000)


def add(db, provider, account, plan, name, at, left, resets_at):
    last = db.execute("select at, remaining, resets_at from readings where (provider, account, plan, name) = (?, ?, ?, ?) "
                      "order by at desc limit 1", (provider, account, plan, name)).fetchone()
    if last:
        same_reset = left == 1 or abs((last[2] or 0) - (resets_at or 0)) < JITTER
        if at <= last[0] or (round(left * 100) == round(last[1] * 100) and same_reset):
            return
    db.execute("insert into readings values (?, ?, ?, ?, ?, ?, ?)", (provider, account, plan, name, at, left, resets_at))


def record(path, reports):
    with closing(opened(path)) as db, db:
        for r in reports:
            for w in r["windows"]:
                if w["left"] is not None:
                    add(db, r["provider"], r["account"], r["plan"], w["name"], r["fetchedAt"], w["left"], w["resetsAt"])


def load(path):
    """Every limit with its readings, oldest first: [when, share left, when it resets]."""
    with closing(opened(path)) as db:
        rows = db.execute("select * from readings order by provider, account, plan, name, at").fetchall()
    return [{**dict(zip(("provider", "account", "plan", "window"), key)), "points": [r[4:] for r in found]}
            for key, found in groupby(rows, key=lambda r: r[:4])]
