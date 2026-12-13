"""Export aggregate GA4 reports for the public visitor statistics widget."""

import base64
import calendar
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

PROPERTY = "475755262"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REPORT_URL = f"https://analyticsdata.googleapis.com/v1beta/properties/{PROPERTY}:runReport"
METRICS = [{"name": name} for name in ("totalUsers", "screenPageViews")]


def send(url, data, headers):
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        body = json.load(error).get("error", {})
        message = body.get("message", body.get("status")) if isinstance(body, dict) else body
        raise RuntimeError(f"{url.split('/')[2]} returned {error.code}: {message}") from None


def token(credentials):
    def encode(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=")

    issued = int(datetime.now(timezone.utc).timestamp())
    claims = {
        "iss": credentials["client_email"],
        "scope": "https://www.googleapis.com/auth/analytics.readonly",
        "aud": TOKEN_URL,
        "iat": issued,
        "exp": issued + 300,
    }
    message = encode(b'{"alg":"RS256","typ":"JWT"}') + b"." + encode(json.dumps(claims).encode())
    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(write_fd, "wb") as pipe:
            pipe.write(credentials["private_key"].encode())
        signature = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", f"/dev/fd/{read_fd}"],
            input=message,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(read_fd,),
            check=True,
        ).stdout
    finally:
        os.close(read_fd)
    data = urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": (message + b"." + encode(signature)).decode(),
    }).encode()
    return send(TOKEN_URL, data, {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]


def report(access, start, end, dimensions=(), filters=()):
    query = {
        "dateRanges": [{"startDate": start, "endDate": end}],
        "metrics": METRICS,
    }
    if dimensions:
        query["dimensions"] = [{"name": name} for name in dimensions]
    if filters:
        query["dimensionFilter"] = {"andGroup": {"expressions": list(filters)}}
    return send(REPORT_URL, json.dumps(query).encode(), {
        "Authorization": f"Bearer {access}",
        "Content-Type": "application/json",
    })


def metric_values(row):
    return [int(value["value"]) for value in row["metricValues"]]


def period(access, start, end, label, total_report=None, filters=()):
    totals = total_report if total_report is not None else report(access, start, end, filters=filters)
    rows = totals.get("rows", [])
    visitors, views = metric_values(rows[0]) if rows else (0, 0)
    by_country = report(access, start, end, ("country", "countryId"), filters)
    countries = []
    for row in by_country.get("rows", []):
        name, code = (value["value"] for value in row["dimensionValues"])
        count = metric_values(row)[0]
        if count and re.fullmatch(r"[A-Z]{2}", code):
            countries.append({"name": name, "code": code, "count": count})
    countries.sort(key=lambda item: (-item["count"], item["name"]))
    top = countries[:10]
    if top:
        exclude = {"notExpression": {"filter": {
            "fieldName": "countryId", "inListFilter": {"values": [country["code"] for country in top]},
        }}}
        rest = report(access, start, end, filters=(*filters, exclude)).get("rows", [])
        others = metric_values(rest[0])[0] if rest else 0
    else:
        others = visitors
    if others:
        top.append({"name": "Others", "code": "", "count": others})
    return {"label": label, "total": visitors, "views": views, "countries": top}


def export(access):
    history_start = "2015-08-14"
    history = report(access, history_start, "today")
    time_zone = ZoneInfo(history["metadata"]["timeZone"])
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start_24 = now - timedelta(hours=24)
    today = now.astimezone(time_zone).date()
    previous_month = (today.replace(day=1) - timedelta(days=1))
    month_start = previous_month.replace(day=min(today.day, calendar.monthrange(previous_month.year, previous_month.month)[1]))
    # Keep minute filtering in GA4 so the API deduplicates visitors over the full window.
    minutes = sorted({
        (start_24 + timedelta(minutes=offset)).astimezone(time_zone).strftime("%Y%m%d%H%M")
        for offset in range(1440)
    })
    # Combine full hours with minute-level boundary filters to limit the API payload.
    hours = {}
    for minute in minutes:
        hours.setdefault(minute[:10], []).append(minute)
    complete = [hour for hour, values in hours.items() if len(values) == 60]
    partial = [minute for values in hours.values() if len(values) != 60 for minute in values]
    expressions = [
        {"filter": {"fieldName": field, "inListFilter": {"values": values}}}
        for field, values in (("dateHour", complete), ("dateHourMinute", partial))
        if values
    ]
    window = {"orGroup": {"expressions": expressions}} if len(expressions) > 1 else expressions[0]
    return {
        "updatedAt": now.isoformat(),
        "periods": {
            "month": period(access, month_start.isoformat(), today.isoformat(), f"{month_start} – {today}"),
            "past24": period(
                access, start_24.astimezone(time_zone).date().isoformat(), today.isoformat(),
                "24 hours before last update", filters=(window,),
            ),
            "history": period(access, history_start, "today", "Since tracking began", total_report=history),
        },
    }


if __name__ == "__main__":
    stats = export(token(json.loads(os.environ["GA4_SERVICE_ACCOUNT_JSON"])))
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(stats, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Generated all three GA4 visitor reports.")
