"""Send a Healthchecks success ping only for a confirmed live delivery.

Run after the delivery artifact has been successfully preserved. Never print URLs.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests


def notify() -> str:
    if os.environ.get("DRY_RUN") != "0":
        return "completion: DRY_RUN — success ping skipped."
    url = os.environ.get("NEWSLETTER_HEALTHCHECK_URL", "")
    if not url:
        return "completion: monitoring not configured."
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname != "hc-ping.com"
                or parsed.username or parsed.password or parsed.port
                or parsed.query or parsed.fragment
                or not parsed.path.strip("/") or parsed.path.count("/") != 1):
            raise ValueError("Invalid monitoring endpoint")
        path = Path(os.environ["NEWSLETTER_STATE_FILE"])
        if path.stat().st_size > 1048576:
            raise ValueError("Record too large")
        record = json.loads(path.read_text(encoding="utf-8"))
        today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
        sent = record.get("sent_urls")
        articles = record.get("articles")
        if (record.get("date") != today or record.get("completed") is not True
                or record.get("pending_urls") != []
                or not isinstance(sent, list) or any(not isinstance(u, str) for u in sent)
                or not isinstance(articles, list)):
            raise ValueError("Delivery not confirmed")
        if articles:
            # The publisher saves normalized URLs. Import only after validation.
            from newsletter import _article_url_key
            if any(not isinstance(a, dict) or not isinstance(a.get("url"), str)
                   or not a["url"] or _article_url_key(a["url"]) not in sent for a in articles):
                raise ValueError("Incomplete delivery")
        elif record.get("notice_sent") is not True:
            raise ValueError("Empty notice not confirmed")
        response = requests.get(url, timeout=10, allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise ValueError("Monitoring rejected ping")
    except (OSError, ValueError, TypeError, KeyError, requests.RequestException):
        # A monitoring outage must not trigger another newsletter delivery.
        return "::warning::completion: success ping not confirmed; delivery was NOT retried. Check monitoring and delivery records."
    return "completion: confirmed live delivery reported to monitoring."


if __name__ == "__main__":
    print(notify())
