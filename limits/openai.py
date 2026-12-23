"""OpenAI API organisation costs. Format from quotio (MIT)."""
from time import time
from urllib.parse import urlencode

from common import setting

from .common import LimitError, bearer, key_source, report, request, usd, window


def fetch(key):
    end, total = int(time()), 0
    query = {"start_time": end - 30 * 86400, "end_time": end, "bucket_width": "1d", "limit": 31}
    if project := setting("OPENAI_PROJECT_ID"):
        query["project_ids"] = project
    for _ in range(20):
        page = request(f"https://api.openai.com/v1/organization/costs?{urlencode(query)}", bearer(key))
        total += sum(float(cost["amount"]["value"]) for day in page["data"] for cost in day["results"] if cost.get("amount"))
        if not page.get("has_more"):
            return [report("OpenAI API", [window("Last 30 days", money=f"{usd(total)} spent")], logs="openai")]
        query["page"] = page["next_page"]
    raise LimitError("The cost list has too many pages")


SOURCES = [key_source("openai-api", "OpenAI API", "OPENAI_ADMIN_KEY",
                      "An admin key from platform.openai.com/settings/organization/admin-keys", fetch,
                      optional={"OPENAI_PROJECT_ID": "Project ID, to count one project only"})]
