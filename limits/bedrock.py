"""AWS Bedrock spend this month, from Cost Explorer. Format from CodexBar (MIT)."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from common import setting

from .common import LimitError, key_source, report, request, usd, window

HOST = "ce.us-east-1.amazonaws.com"


def signed(body, key_id, secret, token, now):
    """Headers for one Cost Explorer POST, with AWS Signature Version 4."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    headers = {"content-type": "application/x-amz-json-1.1", "host": HOST, "x-amz-date": stamp,
               **({"x-amz-security-token": token} if token else {}),
               "x-amz-target": "AWSInsightsIndexService.GetCostAndUsage"}
    names = ";".join(headers)
    canonical = "\n".join(["POST", "/", "", *(f"{name}:{value}" for name, value in headers.items()), "", names,
                           hashlib.sha256(body).hexdigest()])
    day = stamp[:8]
    scope = f"{day}/us-east-1/ce/aws4_request"
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = f"AWS4{secret}".encode()
    for part in (day, "us-east-1", "ce", "aws4_request"):
        key = hmac.digest(key, part.encode(), "sha256")
    signature = hmac.new(key, text.encode(), "sha256").hexdigest()
    headers["authorization"] = f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={names}, Signature={signature}"
    return headers


def fetch(key_id):
    now, total = datetime.now(timezone.utc), 0
    # End is not included, so it is tomorrow. Claude models are billed as services such as
    # "Claude Sonnet 4.5 (Amazon Bedrock Edition)", so the filter is on the service names in the reply.
    query = {"TimePeriod": {"Start": f"{now:%Y-%m}-01", "End": f"{now + timedelta(1):%Y-%m-%d}"}, "Granularity": "MONTHLY",
             "Metrics": ["UnblendedCost"], "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}]}
    for _ in range(5):  # Each page costs $0.01.
        body = json.dumps(query).encode()
        page = request(f"https://{HOST}/", signed(body, key_id, setting("AWS_SECRET_ACCESS_KEY"),
                                                  setting("AWS_SESSION_TOKEN"), now), body)
        total += sum(float(group["Metrics"]["UnblendedCost"]["Amount"]) for month in page["ResultsByTime"]
                     for group in month["Groups"] if "bedrock" in group["Keys"][0].lower())
        if not page.get("NextPageToken"):
            return [report("AWS Bedrock", [window("Month", money=f"{usd(total)} spent")], logs="amazon-bedrock")]
        query["NextPageToken"] = page["NextPageToken"]
    raise LimitError("The cost list has too many pages")


SOURCES = [key_source("bedrock", "AWS Bedrock", "AWS_ACCESS_KEY_ID", "An AWS access key that may call ce:GetCostAndUsage. "
                      "AWS charges $0.01 for each check, so it runs every 6 hours", fetch,
                      also={"AWS_SECRET_ACCESS_KEY": "Secret key"},
                      optional={"AWS_SESSION_TOKEN": "Session token, for temporary keys"}, every=6 * 3600)]
