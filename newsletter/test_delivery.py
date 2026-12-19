import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

import newsletter as n


def article(index=0):
    return {"source": "매체", "url": f"https://example.org/{index}", "published_at": "2026-12-20",
            "source_summary": "발송 기록에 넣으면 안 되는 원문",
            "draft": {"headline": f"기사 {index}", "summary": "한국어 요약", "why_it_matters": "중요성"}}


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "delivery.json"
        env = patch.dict(os.environ, {"DRY_RUN": "0", "NEWSLETTER_STATE_FILE": str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        day = patch.object(n, "_delivery_day", return_value="2026-12-20")
        day.start()
        self.addCleanup(day.stop)

    def test_completed_day_skips_llm_and_sending_on_rerun(self):
        with patch.object(n, "send") as send:
            first = n.publish({"verified": [article()]})
            with patch.object(n.graph, "invoke") as graph:
                second = n.run()
        send.assert_called_once()
        graph.assert_not_called()
        self.assertEqual(first["published_count"], 1)
        self.assertEqual(second["published_count"], 0)
        self.assertIn("중복 발송 생략", second["log"][0])
        stored = self.path.read_text(encoding="utf-8")
        self.assertNotIn("원문", stored)
        self.assertNotIn("OPENAI_API_KEY", stored)

    def test_partial_confirmed_failure_resumes_saved_plan_without_reselecting(self):
        first, second = article(0), article(1)
        split_messages = [n.build_messages([{
            "headline": item["draft"]["headline"], "summary": item["draft"]["summary"],
            "why": item["draft"]["why_it_matters"], "url": item["url"],
        }])[0] for item in (first, second)]
        with patch.object(n, "build_messages", return_value=split_messages):
            with patch.object(n, "send", side_effect=[None, requests.HTTPError("503")]):
                result = n.publish({"verified": [first, second]})
        self.assertTrue(result["publish_failed"])
        self.assertEqual(result["published_count"], 1)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["sent_urls"], [first["url"]])
        self.assertEqual(saved["pending_urls"], [])
        with patch.object(n.graph, "invoke") as graph:
            with patch.object(n, "send") as send:
                retried = n.run()
        graph.assert_not_called()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0]["embeds"][0]["url"], second["url"])
        self.assertEqual(retried["published_count"], 1)
        self.assertTrue(json.loads(self.path.read_text(encoding="utf-8"))["completed"])

    def test_timeout_is_ambiguous_and_not_blindly_resent(self):
        with patch.object(n, "send", side_effect=requests.Timeout("secret-must-not-be-logged")):
            result = n.publish({"verified": [article()]})
        self.assertTrue(result["publish_failed"])
        self.assertNotIn("secret-must-not-be-logged", str(result))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["pending_urls"], [article()["url"]])
        with patch.object(n, "send") as send:
            with patch.object(n.graph, "invoke") as graph:
                held = n.run()
        send.assert_not_called()
        graph.assert_not_called()
        self.assertTrue(held["publish_failed"])
        self.assertIn("수신 여부가 불명확", held["log"][0])

    def test_empty_notice_is_sent_once_and_counts_zero_articles(self):
        with patch.object(n, "send") as send:
            result = n.publish({"verified": []})
            n.run()
        send.assert_called_once()
        self.assertEqual(result["published_count"], 0)
        self.assertIn("검수 통과한 기사가 없습니다", send.call_args.args[0]["content"])
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertTrue(saved["completed"])
        self.assertTrue(saved["notice_sent"])

    def test_total_collection_failure_is_not_reported_as_no_news(self):
        with patch.object(n, "send") as send:
            result = n.publish({"verified": [], "collection_failed": True})
        send.assert_not_called()
        self.assertTrue(result["publish_failed"])
        self.assertFalse(self.path.exists())

    def test_collector_distinguishes_valid_empty_feed_from_total_failure(self):
        with patch.object(n, "SOURCES", (("test", "https://example.org/rss"),)):
            with patch.object(n, "API_SOURCES", ()):
                with patch.object(n.requests, "get", side_effect=requests.Timeout("offline")):
                    failed = n.collect({"log": []})
                with patch.object(n.requests, "get", return_value=Mock(content=b"rss")):
                    with patch.object(n.feedparser, "parse", return_value=Mock(version="rss20", bozo=False, entries=[])):
                        empty = n.collect({"log": []})
        self.assertTrue(failed["collection_failed"])
        self.assertFalse(empty["collection_failed"])

    def test_bad_record_fails_closed(self):
        self.path.write_text("not-json", encoding="utf-8")
        with patch.object(n, "send") as send:
            with self.assertRaisesRegex(ValueError, "중복 방지"):
                n.run()
        send.assert_not_called()

    def test_next_day_gets_fresh_state_and_collects(self):
        with patch.object(n, "send"):
            n.publish({"verified": [article()]})
        with patch.object(n, "_delivery_day", return_value="2026-12-21"):
            with patch.object(n.graph, "invoke", return_value={"log": []}) as graph:
                n.run()
        graph.assert_called_once()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["date"], "2026-12-21")
        self.assertFalse(saved["completed"])

    def test_dry_run_never_changes_delivery_record(self):
        with patch.object(n, "send"):
            n.publish({"verified": [article()]})
        original = self.path.read_bytes()
        with patch.dict(os.environ, {"DRY_RUN": "1"}):
            with patch.object(n.graph, "invoke", return_value={"log": []}):
                n.run()
            n.publish({"verified": [article(1)]})
        self.assertEqual(self.path.read_bytes(), original)

    def test_llm_failure_leaves_retryable_record_without_a_plan(self):
        with patch.object(n.graph, "invoke", side_effect=ValueError("bad LLM response")):
            with self.assertRaises(ValueError):
                n.run()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("articles", saved)
        with patch.object(n.graph, "invoke", return_value={"log": []}) as graph:
            n.run()
        graph.assert_called_once()

    def test_main_exits_nonzero_on_failed_delivery(self):
        with patch.object(n, "run", return_value={"log": ["publish: failed"], "publish_failed": True}):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                with self.assertRaises(SystemExit) as error:
                    n.main([])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("publish: failed", output.getvalue())
