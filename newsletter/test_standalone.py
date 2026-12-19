"""단일 파일의 로컬 모듈 독립성과 내장 수집기를 검증한다."""

import builtins
from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import newsletter_graph as workflow


class StandaloneTests(unittest.TestCase):
    now = datetime(2026, 12, 19, 15, tzinfo=timezone.utc)

    def test_code_runs_without_project_modules_in_notebook(self):
        original_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if name in {"daily_papers", "labor_api", "rss_check"}:
                raise ModuleNotFoundError(name)
            return original_import(name, *args, **kwargs)

        code = Path(workflow.__file__).read_text(encoding="utf-8")
        namespace = {"__name__": "__main__"}
        with patch("builtins.__import__", side_effect=guarded_import):
            with patch.dict("sys.modules", {"ipykernel": Mock()}):
                with patch("sys.argv", ["kernel", "-f", "connection.json"]):
                    with patch("requests.get", side_effect=workflow.requests.Timeout("offline")):
                        with patch("builtins.print") as output:
                            exec(compile(code, "standalone.py", "exec"), namespace)
        self.assertIn("publish:", output.call_args.args[0])
        self.assertEqual(len(namespace["API_SOURCES"]), 2)

    def test_embedded_hf_five_fields_and_filter(self):
        paper = {"paper": {
            "id": "test", "title": "Paper", "summary": "Abstract", "upvotes": 10,
            "submittedOnDailyAt": "2026-12-19T14:00:00Z",
        }}
        with patch.object(workflow.requests, "get", return_value=Mock(
            json=Mock(return_value=[paper, {"paper": {"upvotes": 9}}])
        )):
            result = workflow.from_hf_papers(1, now=self.now)
        self.assertEqual(len(result), 1)
        self.assertEqual(set(result[0]), {"source", "title", "url", "published_at", "summary"})
        self.assertEqual(result[0]["summary"], "Abstract")

    def test_embedded_labor_pagination_and_empty_day(self):
        document = {
            "title": "<b>Labor</b>", "html_url": "https://example.org/notice",
            "publication_date": "2026-12-19", "abstract": None,
        }
        with patch.object(workflow.requests, "get") as get:
            get.side_effect = [Mock(json=Mock(return_value={
                "count": 2, "total_pages": 2, "results": [document],
            })) for _ in range(2)]
            result = workflow.from_federal_register(1, now=self.now)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Labor")
        self.assertEqual(result[0]["summary"], "")
        self.assertEqual(set(result[0]), {"source", "title", "url", "published_at", "summary"})
        self.assertEqual([call.kwargs["params"]["page"] for call in get.call_args_list], [1, 2])
        with patch.object(workflow.requests, "get", return_value=Mock(json=Mock(return_value={"count": 0}))):
            self.assertEqual(workflow.from_federal_register(1, now=self.now), [])

    def test_embedded_input_validation_and_search_limit(self):
        for fetch in (workflow.from_hf_papers, workflow.from_federal_register):
            for hours in (-1, True, "72", float("nan"), float("inf")):
                with self.subTest(fetch=fetch.__name__, hours=hours), self.assertRaises(ValueError):
                    fetch(hours, now=self.now)
            with self.assertRaises(ValueError):
                fetch(now=datetime(2026, 12, 19))
        with patch.object(workflow.requests, "get", return_value=Mock(json=Mock(return_value={
            "count": 2001, "total_pages": 3, "results": [],
        }))):
            with self.assertRaisesRegex(ValueError, "2,000"):
                workflow.from_federal_register(1, now=self.now)
