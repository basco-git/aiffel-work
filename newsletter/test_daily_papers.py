import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import requests

from daily_papers import API_URL, fetch_daily_papers


def paper(paper_id, introduced="2026-12-19T06:00:00Z", votes=10):
    return {"publishedAt": "2020-01-01T00:00:00Z", "paper": {
        "id": paper_id, "title": "논문 제목", "summary": "초록 원문\n둘째 줄",
        "publishedAt": "2020-01-01T00:00:00Z",
        "submittedOnDailyAt": introduced, "upvotes": votes,
        "ai_summary": "사용하면 안 되는 AI 요약",
    }}


class DailyPapersTests(unittest.TestCase):
    now = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)

    def test_window_votes_five_fields_and_abstract(self):
        items = [
            paper("boundary", "2026-12-18T12:00:00Z"),
            paper("old", "2026-12-18T11:59:59Z"),
            paper("now", "2026-12-19T12:00:00Z", 11),
            paper("future", "2026-12-19T12:00:01Z"),
            paper("low", votes=9), paper("missing-date", introduced=None),
            paper("naive", introduced="2026-12-19T06:00:00"),
        ]
        with patch("daily_papers.requests.get", return_value=Mock(json=Mock(return_value=items))) as get:
            result = fetch_daily_papers(24, now=self.now)
        self.assertEqual([item["url"].rsplit("/", 1)[1] for item in result], ["now", "boundary"])
        self.assertEqual(set(result[0]), {"source", "title", "url", "published_at", "summary"})
        self.assertEqual(result[0]["summary"], "초록 원문\n둘째 줄")
        self.assertEqual([call.kwargs["params"]["date"] for call in get.call_args_list],
                         ["2026-12-18", "2026-12-19"])
        self.assertEqual(get.call_args.args, (API_URL,))

    def test_pagination_and_duplicate_paper_ids(self):
        with patch("daily_papers.requests.get") as get:
            get.side_effect = [
                Mock(json=Mock(return_value=[paper("same")] * 100)),
                Mock(json=Mock(return_value=[paper("second")])),
            ]
            result = fetch_daily_papers(12, now=self.now)
        self.assertEqual(len(result), 2)
        self.assertEqual([call.kwargs["params"]["p"] for call in get.call_args_list], [0, 1])

    def test_errors_are_not_reported_as_empty_results(self):
        with patch("daily_papers.requests.get", side_effect=requests.Timeout("timeout")):
            with self.assertRaises(requests.Timeout):
                fetch_daily_papers(now=self.now)
        with patch("daily_papers.requests.get", return_value=Mock(json=Mock(return_value={}))):
            with self.assertRaises(ValueError):
                fetch_daily_papers(now=self.now)

    def test_invalid_arguments(self):
        for hours in (-1, True, "24", float("nan"), float("inf")):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                fetch_daily_papers(hours, now=self.now)
        with self.assertRaises(ValueError):
            fetch_daily_papers(now=datetime(2026, 12, 19))
