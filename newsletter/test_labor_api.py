import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import requests

import newsletter_graph as workflow
from labor_api import SOURCE_NAME, from_federal_register


class LaborAPITests(unittest.TestCase):
    now = datetime(2026, 12, 19, 15, tzinfo=timezone.utc)

    def test_date_window_pagination_and_five_fields(self):
        document = {
            "title": "<b>Labor relations</b>", "html_url": "https://www.federalregister.gov/documents/one",
            "publication_date": "2026-12-19", "abstract": "<p>Labor &amp; law</p>",
        }
        with patch("labor_api.requests.get") as get:
            get.side_effect = [
                Mock(json=Mock(return_value={"count": 2, "total_pages": 2, "results": [document]})),
                Mock(json=Mock(return_value={"count": 2, "total_pages": 2, "results": [document]})),
            ]
            result = from_federal_register(1, now=self.now)
        self.assertEqual(len(result), 1)
        self.assertEqual(set(result[0]), {"source", "title", "url", "published_at", "summary"})
        self.assertEqual(result[0]["summary"], "Labor & law")
        self.assertEqual(result[0]["published_at"], "2026-12-19")
        self.assertEqual([call.kwargs["params"]["page"] for call in get.call_args_list], [1, 2])
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["conditions[agencies][]"], ["labor-department", "national-labor-relations-board"])

    def test_default_72_hours_and_missing_abstract(self):
        payload = {"count": 1, "total_pages": 1, "results": [{
            "title": "노동 공고", "html_url": "https://x/notice",
            "publication_date": "2026-12-16", "abstract": None,
        }]}
        with patch("labor_api.requests.get", return_value=Mock(json=Mock(return_value=payload))) as get:
            result = from_federal_register(now=self.now)
        dates = [call.kwargs["params"]["conditions[publication_date][gte]"] for call in get.call_args_list]
        self.assertEqual(dates, ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19"])
        self.assertEqual(result[0]["summary"], "")

    def test_limit_and_network_errors_are_explicit(self):
        with patch("labor_api.requests.get", side_effect=requests.Timeout("offline")):
            with self.assertRaises(requests.Timeout):
                from_federal_register(1, now=self.now)

    def test_empty_day_response_can_omit_results_and_pages(self):
        with patch("labor_api.requests.get", return_value=Mock(json=Mock(return_value={"count": 0}))):
            self.assertEqual(from_federal_register(1, now=self.now), [])
        payload = {"count": 2001, "total_pages": 3, "results": []}
        with patch("labor_api.requests.get", return_value=Mock(json=Mock(return_value=payload))):
            with self.assertRaisesRegex(ValueError, "2,000"):
                from_federal_register(1, now=self.now)

    def test_registry_and_source_failure_isolation(self):
        self.assertIn((SOURCE_NAME, workflow.from_federal_register), workflow.API_SOURCES)
        failed = Mock(side_effect=requests.Timeout("offline"))
        success = Mock(return_value=[{
            "source": SOURCE_NAME, "title": "Labor notice", "url": "https://x/notice",
            "published_at": "2026-12-19", "summary": "Summary",
        }])
        with patch.object(workflow, "SOURCES", ()):
            with patch.object(workflow, "API_SOURCES", (("HF", failed), (SOURCE_NAME, success))):
                result = workflow.collect({"log": []})
        self.assertEqual(len(result["articles"]), 1)
        self.assertTrue(any("HF 건너뜀" in line for line in result["log"]))
        self.assertEqual(success.call_args.kwargs["hours"], 72)

    def test_invalid_hours_and_naive_time(self):
        for hours in (-1, True, "72", float("nan"), float("inf")):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                from_federal_register(hours, now=self.now)
        with self.assertRaises(ValueError):
            from_federal_register(now=datetime(2026, 12, 19))
