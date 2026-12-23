"""Venice DIEM and dollar balances. Format from CodexBar and oh-my-pi (MIT)."""
from .common import LimitError, SignInAgain, amount, bearer, key_source, number, report, request, window

API = "https://api.venice.ai/api/v1"


def parse(allowed, balances, allocation=None, epoch_ends=None):
    """Each epoch gives new DIEM. allocation is how much, if the reply says."""
    windows = [] if allowed else [window("API calls", 0, money="No balance for API calls")]
    diem = number(balances.get("diem"))
    if diem is not None:
        windows.append(amount("DIEM balance", limit=number(allocation) or None, left=diem, unit="DIEM", resets_at=epoch_ends))
    for key, name in (("usd", "USD balance"), ("bundled_credits", "Bundled credits")):
        left = number(balances.get(key))
        if left is not None:
            windows.append(amount(name, left=left, unit="$"))
    if not windows:
        raise LimitError("Venice sent no balance")
    return report("Venice", windows, logs="venice")


def fetch(key):
    try:
        body = request(f"{API}/billing/balance", bearer(key))
        return [parse(body["canConsume"], body["balances"], body.get("diemEpochAllocation"))]
    except SignInAgain:  # The billing reply needs an admin key. An inference key can read its balance here.
        body = request(f"{API}/api_keys/rate_limits", bearer(key))["data"]
        balances = {name.lower(): value for name, value in body["balances"].items()}
        return [parse(body["accessPermitted"], balances, epoch_ends=body.get("nextEpochBegins"))]


SOURCES = [key_source("venice", "Venice", "VENICE_API_KEY", "An API key from venice.ai", fetch)]
