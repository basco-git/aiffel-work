import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import requests

import notify_completion as nc


class CompletionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "delivery.json"
        self.record = {
            "date": datetime.now(timezone(timedelta(hours=9))).date().isoformat(),
            "completed": True, "pending_urls": [], "sent_urls": ["https://example.org/a"],
            "articles": [{"url": "https://example.org/a?utm_source=rss"}], "notice_sent": False,
        }
        self.save()
        env = patch.dict(os.environ, {
            "DRY_RUN": "0", "NEWSLETTER_STATE_FILE": str(self.path),
            "NEWSLETTER_HEALTHCHECK_URL": "https://hc-ping.com/test-secret",
        })
        env.start()
        self.addCleanup(env.stop)
        self.get = patch.object(nc.requests, "get", return_value=Mock(status_code=200)).start()
        self.addCleanup(patch.stopall)

    def save(self):
        self.path.write_text(json.dumps(self.record), encoding="utf-8")

    def test_confirmed_delivery_pings_once_without_payload(self):
        self.assertIn("reported", nc.notify())
        self.get.assert_called_once_with("https://hc-ping.com/test-secret", timeout=10, allow_redirects=False)

    def test_confirmed_empty_notice_pings(self):
        self.record.update(articles=[], sent_urls=[], notice_sent=True)
        self.save()
        self.assertIn("reported", nc.notify())

    def test_dry_run_and_missing_configuration_do_not_ping(self):
        for key, value in [("DRY_RUN", "1"), ("NEWSLETTER_HEALTHCHECK_URL", "")]:
            with patch.dict(os.environ, {key: value}):
                nc.notify()
        self.get.assert_not_called()

    def test_unconfirmed_corrupt_old_and_incomplete_records_do_not_ping(self):
        for change in [
            {"completed": False}, {"pending_urls": ["unknown"]}, {"date": "2020-01-01"},
            {"sent_urls": []}, {"articles": [], "notice_sent": False}, {"articles": [None]},
        ]:
            with self.subTest(change=change):
                original = self.record.copy()
                self.record.update(change)
                self.save()
                self.assertIn("warning", nc.notify())
                self.record = original
        self.path.write_text("broken", encoding="utf-8")
        self.assertIn("warning", nc.notify())
        self.get.assert_not_called()

    def test_monitoring_failure_never_raises_or_prints_secret(self):
        self.get.side_effect = requests.Timeout("https://hc-ping.com/test-secret")
        result = nc.notify()
        self.assertIn("NOT retried", result)
        self.assertNotIn("test-secret", result)
        self.get.side_effect = None
        self.get.return_value.status_code = 302
        self.assertIn("warning", nc.notify())

    def test_invalid_endpoint_cannot_receive_ping(self):
        for url in ["http://hc-ping.com/secret", "https://evil.example/secret",
                    "https://hc-ping.com/secret/fail", "https://user@hc-ping.com/secret",
                    "https://hc-ping.com/secret?x=1"]:
            with patch.dict(os.environ, {"NEWSLETTER_HEALTHCHECK_URL": url}):
                self.assertIn("warning", nc.notify())
        self.get.assert_not_called()
