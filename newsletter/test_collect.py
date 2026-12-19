import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import requests

import newsletter_graph as workflow
from rss_check import KST


class CollectTests(unittest.TestCase):
    def setUp(self):
        sources_patch = patch.object(workflow, "API_SOURCES", (
            ("Hugging Face Daily Papers", workflow.from_hf_papers),
        ))
        sources_patch.start()
        self.addCleanup(sources_patch.stop)
        api_patch = patch.object(workflow, "fetch_daily_papers", return_value=[])
        self.fetch_papers = api_patch.start()
        self.addCleanup(api_patch.stop)

    def test_default_72_hours_merges_and_deduplicates_across_sources(self):
        self.fetch_papers.return_value = [
            {"source": "Hugging Face Daily Papers", "title": "중복 논문",
             "url": "https://huggingface.co/papers/123?utm_source=api",
             "published_at": "2026-12-19T00:00:00+00:00", "summary": "초록"},
            {"source": "Hugging Face Daily Papers", "title": "별도 논문",
             "url": "https://huggingface.co/papers/456",
             "published_at": "2026-12-19T00:00:00+00:00", "summary": "초록"},
        ]
        entries = [
            {"title": "RSS 기사", "link": "https://huggingface.co/papers/123?utm_medium=rss",
             "published": "2026-12-16 12:00:00"},
            {"title": "오래된 글", "link": "https://x/old",
             "published": "2026-12-16 11:59:59"},
        ]
        now = datetime(2026, 12, 19, 12, tzinfo=KST)
        with patch.object(workflow, "SOURCES", (("테스트 RSS", "https://x/rss"),)):
            with patch.object(workflow, "datetime") as clock:
                clock.now.return_value = now
                with patch.object(workflow.requests, "get", return_value=Mock(content=b"rss")):
                    with patch.object(workflow.feedparser, "parse", return_value=Mock(
                        version="rss20", bozo=False, entries=entries
                    )):
                        result = workflow.collect({"log": []})
        self.fetch_papers.assert_called_once_with(hours=72, now=now)
        self.assertEqual(len(result["articles"]), 2)
        self.assertEqual(result["articles"][0]["title"], "RSS 기사")
        self.assertIn("최근 72시간", result["log"][-1])

    def test_api_timeout_preserves_rss_articles_and_logs_name(self):
        self.fetch_papers.side_effect = requests.Timeout("no response")
        feed = Mock(version="rss20", bozo=False, entries=[{
            "title": "RSS 기사", "link": "https://x/article",
            "published": datetime.now(KST).isoformat(),
        }])
        with patch.object(workflow.requests, "get", return_value=Mock(content=b"rss")):
            with patch.object(workflow.feedparser, "parse", return_value=feed):
                result = workflow.collect({"log": []})
        self.assertEqual(len(result["articles"]), 1)
        self.assertTrue(any("Hugging Face Daily Papers 건너뜀" in line for line in result["log"]))

    def test_rss_failure_does_not_prevent_api_collection(self):
        self.fetch_papers.return_value = [{
            "source": "Hugging Face Daily Papers", "title": "논문",
            "url": "https://huggingface.co/papers/123",
            "published_at": datetime.now(KST).isoformat(), "summary": "초록",
        }]
        with patch.object(workflow.requests, "get", side_effect=requests.Timeout("offline")):
            result = workflow.collect({"log": []})
        self.assertEqual(len(result["articles"]), 1)
        self.fetch_papers.assert_called_once()
        for name, _ in workflow.SOURCES:
            self.assertTrue(any(f"{name} 건너뜀" in line for line in result["log"]))

    def test_promotional_titles_are_excluded_and_counted(self):
        entries = [
            {"title": title, "link": f"https://x/{i}", "published": date}
            for i, (title, date) in enumerate([
                ("노동법 강의 할인", "2026-12-19 10:00:00"),
                ("<b>이벤트</b> 안내", "2026-12-19 10:00:00"),
                ("노사관계 웨비나", "2026-12-19 10:00:00"),
                ("할인 이벤트 웨비나", "2026-12-19 10:00:00"),
                ("노동법 판결 분석", "2026-12-19 10:00:00"),
                ("과거 할인 안내", "2026-12-01 10:00:00"),
            ])
        ]
        entries[-2]["summary"] = "할인 이벤트 웨비나(제목이 아니므로 제외하지 않음)"
        with patch.object(workflow, "SOURCES", (("테스트", "https://x/rss"),)):
            with patch.object(workflow, "datetime") as clock:
                clock.now.return_value = datetime(2026, 12, 19, 12, tzinfo=KST)
                with patch.object(workflow.requests, "get", return_value=Mock(content=b"rss")):
                    with patch.object(workflow.feedparser, "parse", return_value=Mock(
                        version="rss20", bozo=False, entries=entries
                    )):
                        result = workflow.collect({"log": []}, hours=24)
        self.assertEqual([a["title"] for a in result["articles"]], ["노동법 판결 분석"])
        self.assertIn("4건 제외", result["log"][-1])

    def test_only_utm_parameters_are_removed(self):
        key = workflow._article_url_key
        self.assertEqual(
            key("https://x/a?id=1&utm_source=r&tag=a%20b&tag=c&blank=#part"),
            "https://x/a?id=1&tag=a%20b&tag=c&blank=#part",
        )
        self.assertEqual(key("https://x/a?utm_medium=r"), "https://x/a")
        self.assertEqual(key("https://x/a?%75tm_source=r&id=1"), "https://x/a?id=1")
        for url in (
            "https://x/a?UTM_source=r", "https://x/a?not_utm_source=r",
            "https://x/a?b=2&a=1#part", "https://x/a?value=a+b",
        ):
            self.assertEqual(key(url), url)
        self.assertNotEqual(key("https://x/a?id=1"), key("https://x/a?id=2"))
        self.assertNotEqual(key("https://x/a#one"), key("https://x/a#two"))

    def test_collection_window_deduplication_and_source_failure(self):
        def entry(url, date="2026-12-19 10:00:00"):
            return {"link": url, "published": date, "title": "노동법", "summary": "<p>요약</p>"}

        feeds = [
            Mock(version="rss20", bozo=False, entries=[
                entry("https://x/a?id=1&utm_source=first", "2026-12-18 12:00:00"),
                entry("https://x/old", "2026-12-18 11:59:59"),
                entry("https://x/future", "2026-12-19 12:00:01"),
                entry("https://x/unknown", "bad date"), entry(""),
            ]),
            Mock(version="rss20", bozo=False, entries=[
                entry("https://x/a?id=1&utm_campaign=second"),
                entry("https://x/a?id=2", "2026-12-19 12:00:00"),
                entry("https://x/a?id=1#part"),
            ]),
        ]
        state = {"log": ["기존 기록"]}
        with patch.object(workflow, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 19, 12, tzinfo=KST)
            with patch.object(workflow.requests, "get") as get:
                get.side_effect = [Mock(content=b"one"), requests.Timeout("no response"), Mock(content=b"two")]
                with patch.object(workflow.feedparser, "parse", side_effect=feeds):
                    result = workflow.collect(state, hours=24)
        self.assertEqual(len(result["articles"]), 3)
        self.assertEqual(result["articles"][0]["url"], "https://x/a?id=1&utm_source=first")
        self.assertEqual(result["articles"][0]["summary_chars"], 2)
        self.assertIn("0건 제외", result["log"][-1])
        self.assertTrue(any("참여와혁신 건너뜀" in line for line in result["log"]))
        self.assertEqual(state, {"log": ["기존 기록"]})

    def test_invalid_hours(self):
        for hours in (-1, float("inf"), float("nan"), "24", True):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                workflow.collect({"log": []}, hours=hours)

    def test_all_sources_fail(self):
        with patch.object(workflow.requests, "get", side_effect=requests.ConnectionError("offline")):
            result = workflow.collect({"log": []})
        self.assertEqual(result["articles"], [])
        for name, _ in workflow.SOURCES:
            self.assertTrue(any(name in line for line in result["log"]))


if __name__ == "__main__":
    unittest.main()
