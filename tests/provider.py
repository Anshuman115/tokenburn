"""A provider that answers from a dict, so a limit check runs whole with no network."""
import json
from contextlib import contextmanager
from unittest import mock
from urllib.error import HTTPError

from limits import common


@contextmanager
def provider(replies, **settings):
    """replies is {end of the address: reply}. A reply is data for JSON, text, or an HTTP error code. An address that is not
    there answers 404. Only the given settings are set. Yields the requests made."""
    asked = []

    def open(ask, timeout):
        asked.append(ask)
        reply = next((reply for end, reply in replies.items() if ask.full_url.endswith(end)), 404)
        if isinstance(reply, int):
            raise HTTPError(ask.full_url, reply, "", {}, None)
        return common.Reply((reply if isinstance(reply, str) else json.dumps(reply)).encode())

    with mock.patch("common.config", return_value={"settings": settings}), mock.patch.dict("os.environ", {}, clear=True), \
            mock.patch.object(common.OPENER, "open", open):
        yield asked


def check(module, replies, **settings):
    """The only report of a module's only source."""
    with provider(replies, **settings):
        source, = module.SOURCES
        assert source.found()
        report, = source.fetch()
    return report


def left(report):
    return {w["name"]: w["left"] if w["left"] is None else round(w["left"], 4) for w in report["windows"]}


def money(report):
    return {w["name"]: w["money"] for w in report["windows"]}


def times(report):
    return {w["name"]: (w["resetsAt"], w["duration"]) for w in report["windows"]}
