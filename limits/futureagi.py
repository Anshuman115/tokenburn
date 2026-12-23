"""Future AGI free allowances and cost. Format from CodexBar (MIT)."""
from common import setting, utc

from .common import LimitError, amount, key_source, report, request


def fetch(key):
    reply = request("https://api.futureagi.com/usage/v2/usage-overview/",
                    {"X-Api-Key": key, "X-Secret-Key": setting("FI_SECRET_KEY")})
    if reply.get("status") is not True:
        raise LimitError("Future AGI did not return a usage overview")
    data = reply["result"]
    start, end = utc(data["billing_period_start"]), utc(data["billing_period_end"])  # These can be dates with no time.
    windows = [amount(meter["display_name"], meter["current_usage"], meter["free_allowance"], unit=meter["display_unit"],
                      resets_at=end, duration=end - start) for meter in data["dimensions"]]
    windows.append(amount("Estimated cost", data["total_estimated_cost"], unit="$"))
    return [report("Future AGI", windows, plan=data.get("plan_display_name"))]


SOURCES = [key_source("futureagi", "Future AGI", "FI_API_KEY", "A Future AGI API key and its secret key", fetch,
                      also={"FI_SECRET_KEY": "Secret key"})]
