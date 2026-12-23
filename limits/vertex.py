"""Vertex AI quotas from Google Cloud Monitoring. Format from CodexBar (MIT)."""
import re
import subprocess
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from common import folder, setting

from .common import LimitError, SignInAgain, Source, bearer, claims, program, read_json, report, request, window


def gcloud_folder():
    return folder("CLOUDSDK_CONFIG", "~/.config/gcloud")


def credentials_file():
    return folder("GOOGLE_APPLICATION_CREDENTIALS", gcloud_folder() / "application_default_credentials.json")


def found():
    return bool(program("gcloud")) and credentials_file().is_file()


def project_of(saved):
    if saved.get("project_id"):  # Only a service account's file names its project.
        return saved["project_id"]
    config = gcloud_folder() / "configurations/config_default"
    if config.is_file() and (line := re.search(r"^project\s*=\s*(\S+)", config.read_text(), re.M)):
        return line[1]
    return setting("GOOGLE_CLOUD_PROJECT") or setting("GCLOUD_PROJECT") or setting("CLOUDSDK_CORE_PROJECT")


def access_token():
    """gcloud owns the login, so it makes the short-lived token."""
    reply = subprocess.run([program("gcloud"), "auth", "application-default", "print-access-token"],
                           capture_output=True, text=True, timeout=20)
    if reply.returncode:
        raise SignInAgain("Run gcloud auth application-default login")
    return reply.stdout.strip()


def fetch():
    saved = read_json(credentials_file())
    project = project_of(saved)
    if not project:
        raise LimitError("No Google Cloud project is set. Run gcloud config set project")
    headers = bearer(access_token())
    try:
        usage, limits = series(headers, project, "allocation/usage"), series(headers, project, "limit")
    except SignInAgain as error:
        if error.code == 403:
            raise LimitError("Google Cloud refused. The account needs the Monitoring Viewer role on this project") from None
        raise
    return [parse(usage, limits, saved.get("client_email") or claims(saved.get("id_token")).get("email") or project)]


def series(headers, project, metric):
    end = datetime.now(timezone.utc)
    query = {"filter": f'metric.type="serviceruntime.googleapis.com/quota/{metric}" AND resource.type="consumer_quota" '
                       'AND resource.label.service="aiplatform.googleapis.com"',
             "interval.startTime": (end - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "interval.endTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "aggregation.alignmentPeriod": "3600s", "aggregation.perSeriesAligner": "ALIGN_MAX", "view": "FULL"}
    url = f"https://monitoring.googleapis.com/v3/projects/{quote(project, safe='')}/timeSeries?"
    out = []
    for _ in range(100):
        data = request(url + urlencode(query), headers)
        out += data.get("timeSeries") or []
        if not data.get("nextPageToken"):
            return out
        query["pageToken"] = data["nextPageToken"]
    raise LimitError("Google Cloud has too many quotas to read")


def highest(entries):
    """{(quota, limit name, location): highest value}"""
    out = {}
    for entry in entries:
        metric, resource = entry["metric"].get("labels") or {}, entry["resource"].get("labels") or {}
        name = metric.get("quota_metric") or resource.get("quota_id")
        values = [float(point["value"].get("doubleValue", point["value"].get("int64Value", 0))) for point in entry["points"]]
        if name and values:
            key = name, metric.get("limit_name", ""), resource.get("location", "global")
            out[key] = max(out.get(key, 0), *values)
    return out


def parse(usage, limits, account=""):
    """Only the quota closest to its limit. A project has hundreds."""
    limits, shares = {key: most for key, most in highest(limits).items() if most > 0}, []
    for (name, limit_name, location), used in highest(usage).items():
        most = limits.get((name, limit_name, location))
        if not most and not limit_name:  # Usage can come without a limit name. Take the limit only if there is just one.
            same = [value for key, value in limits.items() if (key[0], key[2]) == (name, location)]
            most = same[0] if len(same) == 1 else None
        if most:
            shares.append((used / most, name.rpartition("/")[2]))
    if not shares:
        raise LimitError("No Vertex AI quota use in the last day")
    share, name = max(shares)
    return report("Vertex AI", [window(f"Quota, {name}", 1 - share)], account, logs="google-vertex")


SOURCES = [Source("vertex", "Vertex AI", "Signed in with gcloud auth application-default login", found, fetch)]
