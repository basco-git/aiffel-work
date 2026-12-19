import json
import threading
import unittest
from unittest.mock import Mock, patch

import newsletter_graph as workflow


def article(index=0, summary=None):
    return {
        "title": f"노사관계 {index}", "summary": "가" * workflow.MIN_SUMMARY if summary is None else summary,
        "source": "test", "url": f"https://example.org/{index}", "published_at": "2026-12-19",
    }


class ReportTests(unittest.TestCase):
    def test_korean_ratio_ignores_numbers_spaces_and_punctuation(self):
        self.assertEqual(workflow._low_korean_fields({
            "headline": "노동법 2026 — NLRB!", "summary": "한국어 요약입니다.",
        }), [])
        self.assertEqual(workflow._low_korean_fields({
            "headline": "가" + "a" * 20, "summary": "2026 !!!",
        }), ["headline", "summary"])

    def test_either_headline_or_summary_retries_once_and_logs_article(self):
        korean = {"headline": "노동 정책 변화", "summary": "노사관계에 관한 요약입니다.",
                  "why_it_matters": "노동 정책에 영향을 줍니다."}
        candidate = article()
        for field in ("headline", "summary"):
            first = {**korean, field: "English text with almost no Korean"}
            with self.subTest(field=field), patch.object(workflow, "draft", side_effect=[first, korean]) as draft:
                result = workflow.report({"article": candidate, "selection_index": 0})
            self.assertEqual(draft.call_count, 2)
            self.assertEqual(draft.call_args.kwargs, {"korean_retry": True})
            self.assertEqual(draft.call_args.args, (candidate["title"], candidate["summary"]))
            self.assertTrue(any(candidate["title"] in line and "재작성 1회 요청" in line
                                and field in line for line in result["log"]))
            self.assertEqual(result["reports"][0]["draft"], korean)
            self.assertEqual(result["reports"][0]["source_summary"], candidate["summary"])
            self.assertFalse(result["reports"][0]["korean_warning"])

    def test_second_english_result_is_warned_without_third_call(self):
        english = {"headline": "Labor policy", "summary": "New labor legislation", "why_it_matters": "Impact"}
        with patch.object(workflow, "draft", return_value=english) as draft:
            result = workflow.report({"article": article(), "selection_index": 0})
        self.assertEqual(draft.call_count, 2)
        self.assertTrue(result["reports"][0]["korean_warning"])
        self.assertTrue(any("추가 요청 없이" in line for line in result["log"]))

    def test_korean_draft_does_not_retry(self):
        korean = {"headline": "노동 정책", "summary": "한국어 요약입니다.", "why_it_matters": "의미"}
        with patch.object(workflow, "draft", return_value=korean) as draft:
            result = workflow.report({"article": article(), "selection_index": 0})
        draft.assert_called_once()
        self.assertEqual(len(result["log"]), 1)
        self.assertFalse(result["reports"][0]["korean_warning"])

    def test_retry_request_explicitly_asks_for_korean(self):
        korean = {"headline": "노동 정책", "summary": "한국어 요약", "why_it_matters": "의미"}
        response = Mock(json=Mock(return_value={"choices": [{
            "message": {"content": json.dumps(korean)},
        }]}))
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=response) as post:
                workflow.draft("Labor policy", "Original summary", korean_retry=True)
        messages = post.call_args.kwargs["json"]["messages"]
        self.assertIn("반드시 자연스러운 한국어", messages[0]["content"])
        self.assertEqual(json.loads(messages[1]["content"])["summary"], "Original summary")

    def test_verification_feedback_is_sent_with_original_evidence(self):
        generated = {"headline": "제목", "summary": "요약", "why_it_matters": "의미"}
        response = Mock(json=Mock(return_value={"choices": [{
            "message": {"content": json.dumps(generated)},
        }]}))
        feedback = ["why: 근거 없는 이름 추가"]
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=response) as post:
                workflow.draft("원제목", "받은 요약", verification_feedback=feedback)
        messages = post.call_args.kwargs["json"]["messages"]
        self.assertEqual(json.loads(messages[1]["content"]), {
            "title": "원제목", "summary": "받은 요약", "verification_feedback": feedback,
        })
        self.assertIn("검수 의견 자체를 새로운 사실의 근거로 쓰지", messages[0]["content"])

    def test_send_one_worker_per_selected_article_and_empty_route(self):
        candidates = [article(i) for i in range(3)]
        tasks = workflow.dispatch_reports({"selected_articles": candidates})
        self.assertEqual([task.node for task in tasks], ["report"] * 3)
        self.assertEqual([task.arg["article"] for task in tasks], candidates)
        self.assertEqual([task.arg["selection_index"] for task in tasks], [0, 1, 2])
        self.assertEqual(workflow.dispatch_reports({}), "publish")

    def test_short_missing_and_whitespace_summaries_skip_llm(self):
        with patch.object(workflow, "draft") as draft:
            for summary in (None, "", " " * 200, "가" * (workflow.MIN_SUMMARY - 1)):
                candidate = article(summary="") if summary is None else article(summary=summary)
                if summary is None:
                    candidate.pop("summary")
                result = workflow.report({"article": candidate, "selection_index": 0})
                self.assertEqual(result["reports"], [])
                self.assertIn("제공 요약", result["log"][0])
                self.assertIn("MIN_SUMMARY", result["log"][0])
            draft.assert_not_called()

    def test_exact_threshold_and_original_summary_preserved(self):
        candidate = article(summary="  " + "가" * workflow.MIN_SUMMARY + "\n")
        generated = {"title": "새 제목", "summary": "새 요약", "why_it_matters": "의미"}
        with patch.object(workflow, "draft", return_value=generated) as draft:
            result = workflow.report({"article": candidate, "selection_index": 2})
        draft.assert_called_once_with(candidate["title"], candidate["summary"])
        item = result["reports"][0]
        self.assertEqual(item["source_summary"], candidate["summary"])
        self.assertEqual(item["draft"], generated)
        self.assertEqual(item["selection_index"], 2)
        self.assertEqual(item["url"], candidate["url"])

    def test_parallel_fanout_merges_results_and_verifies_once(self):
        candidates = [article(i) for i in range(3)]
        barrier = threading.Barrier(3, timeout=10)

        def fake_draft(title, summary):
            barrier.wait()  # 순차 실행이면 이 테스트는 실패한다.
            return {"title": title, "summary": "요약", "why_it_matters": "의미"}

        def fake_verify(state):
            self.assertEqual(len(state["reports"]), 3)
            return {"log": ["verify: 검수"]}

        with patch.object(workflow, "collect", return_value={"articles": candidates, "log": []}):
            with patch.object(workflow, "draft", side_effect=fake_draft) as draft:
                with patch.object(workflow, "verify", side_effect=fake_verify) as verify:
                    result = workflow.graph.invoke({"log": []})
        self.assertEqual(draft.call_count, 3)
        verify.assert_called_once()
        self.assertEqual(sorted(item["selection_index"] for item in result["reports"]), [0, 1, 2])
        self.assertEqual(sum("] report:" in line for line in result["log"]), 3)

    def test_zero_selected_goes_directly_to_publish(self):
        with patch.object(workflow, "collect", return_value={"articles": [], "log": []}):
            with patch.object(workflow, "report") as report:
                with patch.object(workflow, "verify") as verify:
                    with patch.object(workflow, "draft") as draft:
                        result = workflow.graph.invoke({"log": []})
        report.assert_not_called()
        verify.assert_not_called()
        draft.assert_not_called()
        self.assertIn("publish:", result["log"][-1])

    def test_draft_uses_title_and_summary_and_validates_three_fields(self):
        generated = {"headline": "제목", "summary": "요약", "why_it_matters": "의미"}
        response = Mock(json=Mock(return_value={"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps(generated)},
        }]}))
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=response) as post:
                self.assertEqual(workflow.draft("원제목", "원요약"), generated)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(json.loads(payload["messages"][1]["content"]),
                         {"title": "원제목", "summary": "원요약"})
        for content in ('{}', 'null', '{"headline":"제목","summary":"","why_it_matters":"의미"}'):
            response.json.return_value = {"choices": [{"message": {"content": content}}]}
            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                with patch.object(workflow.requests, "post", return_value=response):
                    with self.assertRaisesRegex(ValueError, "초안 응답"):
                        workflow.draft("원제목", "원요약")
