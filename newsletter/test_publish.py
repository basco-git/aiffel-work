import os
import unittest
from unittest.mock import Mock, patch

import requests

import newsletter_graph as workflow


def verified(index=0):
    return {
        "draft": {"headline": f"노동 뉴스 {index}", "summary": "기사 요약", "why_it_matters": "중요한 이유"},
        "source": "매체", "url": f"https://example.org/{index}", "published_at": "2026-12-19",
        "source_summary": "검수용 원문", "source_title": "원제목", "selection_index": index,
        "korean_warning": False, "internal": "전송하면 안 됨",
    }


class PublishTests(unittest.TestCase):
    def test_only_exact_zero_enables_send(self):
        for value in (None, "", "1", "false", "False", " 0", "0 "):
            with self.subTest(value=value), patch.dict("os.environ", {}, clear=True):
                if value is not None:
                    os.environ["DRY_RUN"] = value
                with patch.object(workflow, "send") as send:
                    result = workflow.publish({"verified": [verified()]})
                send.assert_not_called()
                self.assertEqual(result["published_count"], 0)
                self.assertIn("실제 발송 0건", result["log"][-1])

    def test_allowlisted_publication_fields_only(self):
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(workflow, "send") as send:
                result = workflow.publish({"verified": [verified(0), verified(1)], "reports": [verified(2)]})
        self.assertEqual(send.call_count, 1)
        payload = send.call_args_list[0].args[0]
        self.assertEqual(set(payload), {"content", "embeds", "allowed_mentions"})
        self.assertEqual(payload["embeds"][0]["fields"][0]["value"], "중요한 이유")
        self.assertNotIn("검수용 원문", str(payload))
        self.assertNotIn("전송하면 안 됨", str(payload))
        self.assertEqual(result["published_count"], 2)
        self.assertIn("실제 발송 2건", result["log"][-1])

    def test_empty_verified_never_sends_unverified_reports(self):
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(workflow, "send") as send:
                result = workflow.publish({"reports": [verified()]})
        send.assert_called_once()
        self.assertIn("검수 통과한 기사가 없습니다", send.call_args.args[0]["content"])
        self.assertEqual(send.call_args.args[0]["embeds"], [])
        self.assertEqual(result["published_count"], 0)

    def test_failed_sends_are_not_counted_and_secrets_not_logged(self):
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(workflow, "send", side_effect=[requests.Timeout("secret-token"), None]):
                result = workflow.publish({"verified": [verified(0), verified(1)]})
        self.assertEqual(result["published_count"], 0)
        self.assertNotIn("secret-token", str(result["log"]))

    def test_missing_publication_fields_are_skipped(self):
        item = verified()
        item["draft"]["summary"] = ""
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(workflow, "send") as send:
                result = workflow.publish({"verified": [item]})
        send.assert_not_called()
        self.assertEqual(result["published_count"], 0)

    def test_send_posts_to_configured_webhook_without_redirects(self):
        with patch.dict("os.environ", {"DRY_RUN": "0", "NEWSLETTER_WEBHOOK_URL": "https://example.org/publish"}):
            with patch.object(workflow.requests, "post", return_value=Mock(status_code=202)) as post:
                workflow.send({"headline": "제목"})
        post.assert_called_once_with("https://example.org/publish", json={"headline": "제목", "username": "로동뉴우스"},
                                     timeout=(5, 30), allow_redirects=False)

    def test_send_itself_requires_opt_in_and_https_destination(self):
        for env in ({}, {"DRY_RUN": "0"},
                    {"DRY_RUN": "0", "NEWSLETTER_WEBHOOK_URL": "http://example.org"}):
            with patch.dict("os.environ", env, clear=True):
                with patch.object(workflow.requests, "post") as post:
                    with self.assertRaises(ValueError):
                        workflow.send({})
                post.assert_not_called()

    def test_redirects_and_http_errors_are_not_success(self):
        for response in (Mock(status_code=302), Mock(status_code=500, raise_for_status=Mock(side_effect=requests.HTTPError()))):
            with patch.dict("os.environ", {"DRY_RUN": "0", "NEWSLETTER_WEBHOOK_URL": "https://example.org"}):
                with patch.object(workflow.requests, "post", return_value=response):
                    with self.assertRaises((ValueError, requests.HTTPError)):
                        workflow.send({})
