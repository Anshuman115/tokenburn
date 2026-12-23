"""What a Wayfinder gateway spent and saved. It has no quota and needs no login. Format from CodexBar (MIT)."""
from .common import address, key_source, report, request, usd, window


def fetch(_):
    data = request(address("WAYFINDER_GATEWAY_URL") + "/v1/savings?period=30d")
    if data["priced"]:
        text = f"{usd(data['realized'])} spent, {usd(data['saved'])} saved"
    else:  # Without prices the amounts are not dollars.
        text = f"{data['requests']:,} requests, {data['saved_pct']:g}% saved"
    return [report("Wayfinder", [window("Last 30 days", money=text)])]


SOURCES = [key_source("wayfinder", "Wayfinder", "WAYFINDER_GATEWAY_URL",
                      "The gateway address, such as http://127.0.0.1:8088", fetch)]
