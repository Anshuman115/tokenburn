"""What one Exa API key spent this month. Format from CodexBar (MIT)."""
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

from common import setting

from .common import LimitError, amount, key_source, report, request


def fetch(key):
    id = setting("EXA_API_KEY_ID")
    if id in (".", ".."):  # quote() keeps these, and they would change the path.
        raise LimitError("The Exa API key ID is not valid")
    now = datetime.now(timezone.utc)
    query = urlencode({"start_date": f"{now:%Y-%m-01T00:00:00.000Z}", "end_date": f"{now:%Y-%m-%dT%H:%M:%S.000Z}"})
    data = request(f"https://admin-api.exa.ai/team-management/api-keys/{quote(id, safe='')}/usage?{query}",
                   {"x-api-key": key})
    return [report("Exa", [amount("Month", data["total_cost_usd"], unit="$")])]


SOURCES = [key_source("exa", "Exa", "EXA_SERVICE_KEY", "A service key from Exa Team Management", fetch,
                      also={"EXA_API_KEY_ID": "ID of the API key to report on"})]
