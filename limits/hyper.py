"""Charm Hyper credits. Format from CodexBar (MIT)."""
from .common import amount, bearer, key_source, report, request


def fetch(key):
    data = request("https://hyper.charm.land/v1/credits", bearer(key))
    return [report("Charm Hyper", [amount("Hypercredits", left=round(data["balance"], 2), unit="HC")])]


SOURCES = [key_source("hyper", "Charm Hyper", "HYPER_API_KEY", "An API key from hyper.charm.land", fetch)]
