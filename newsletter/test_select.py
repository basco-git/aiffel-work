import json
import unittest
from unittest.mock import Mock, patch

import requests

import newsletter_graph as workflow


def articles(count):
    return [{
        "source": "test", "title": f"노사관계 {i}", "url": f"https://example.org/{i}",
        "published_at": "2026-12-19", "summary": "노동 정책 변화",
    } for i in range(count)]


def response(ids):
    return Mock(json=Mock(return_value={
        "choices": [{"message": {"content": json.dumps({"ids": ids})}}],
    }))


class SelectTests(unittest.TestCase):
    def test_missing_or_empty_articles_never_call_llm_and_clear_selection(self):
        with patch.object(workflow.requests, "post") as post:
            for state in ({"log": []}, {"articles": [], "selected_articles": articles(1)}):
                result = workflow.select(state)
                self.assertEqual(result["selected_articles"], [])
                self.assertIn("0건", result["log"][0])
            post.assert_not_called()

    def test_95_articles_preliminaries_and_final(self):
        candidates = articles(95)
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post") as post:
                post.side_effect = [response(list(range(8))) for _ in range(3)] + [
                    response([23, 16, 8, 1, 0]),
                ]
                result = workflow.select({"articles": candidates})
        self.assertEqual(post.call_count, 4)
        sent = [json.loads(call.kwargs["json"]["messages"][1]["content"])
                for call in post.call_args_list]
        self.assertEqual([len(batch) for batch in sent], [40, 40, 15, 24])
        self.assertEqual([item["url"] for item in result["selected_articles"]],
                         [candidates[i]["url"] for i in [87, 80, 40, 1, 0]])
        for text in ("40건 → 8건", "15건 → 8건", "본선 후보 24건", "24건 → 최종 5건"):
            self.assertTrue(any(text in log for log in result["log"]), text)
        self.assertEqual(len(candidates), 95)
        self.assertNotIn("score", candidates[0])

    def test_small_inputs_and_partial_batch(self):
        for count, calls, final_pool in [(1, 0, 1), (5, 0, 5), (6, 1, 6),
                                          (8, 1, 8), (9, 2, 8), (40, 2, 8),
                                          (41, 2, 9), (80, 3, 16)]:
            with self.subTest(count=count):
                with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                    with patch.object(workflow.requests, "post") as post:
                        preliminary_calls = count // 40 + (count % 40 > 8)
                        post.side_effect = [response(list(range(8))) for _ in range(preliminary_calls)] + (
                            [response(list(range(5)))] if count > 5 else []
                        )
                        result = workflow.select({"articles": articles(count)})
                self.assertEqual(post.call_count, calls)
                self.assertEqual(len(result["selected_articles"]), min(5, count))
                self.assertTrue(any(f"본선 후보 {final_pool}건" in line
                                    for line in result["log"]))

    def test_invalid_responses_are_not_silently_replaced(self):
        for ids in ([0], [0, 0, 1, 2, 3], [0, 1, 2, 3, 99], [True, 1, 2, 3, 4]):
            with self.subTest(ids=ids), patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                with patch.object(workflow.requests, "post", return_value=response(ids)):
                    with self.assertRaisesRegex(ValueError, "선정 응답"):
                        workflow.select({"articles": articles(6)})
        bad = Mock(json=Mock(return_value={"choices": [{"message": {"content": "not JSON"}}]}))
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=bad):
                with self.assertRaises(ValueError):
                    workflow.select({"articles": articles(6)})

    def test_missing_key_and_http_errors_are_explicit(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
                workflow.select({"articles": articles(6)})
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", side_effect=requests.Timeout("offline")):
                with self.assertRaises(requests.Timeout):
                    workflow.select({"articles": articles(6)})

    def test_invalid_selection_is_retried_with_constraints(self):
        candidates = articles(6)
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post") as post:
                post.side_effect = [response([0, 0, 1, 2, 3]), response([5, 4, 3, 2, 1])]
                result = workflow.select({"articles": candidates})
        self.assertEqual(post.call_count, 2)
        self.assertEqual(result["selected_articles"], candidates[:0:-1])
        payload = post.call_args.kwargs["json"]
        schema = payload["response_format"]["json_schema"]["schema"]["properties"]["ids"]
        self.assertEqual(schema["minItems"], 5)
        self.assertEqual(schema["maxItems"], 5)
        self.assertEqual(schema["items"]["enum"], list(range(6)))
        self.assertIn("중복", payload["messages"][-1]["content"])

    def test_invalid_selection_stops_after_three_calls(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=response([0])) as post:
                with self.assertRaisesRegex(ValueError, "검증 3회 실패.*반환된 ID 1개"):
                    workflow.select({"articles": articles(6)})
        self.assertEqual(post.call_count, 3)

    def test_graph_passes_articles_and_stores_selection(self):
        candidates = articles(5)
        with patch.object(workflow, "collect", return_value={"articles": candidates, "log": ["collect: 5건"]}):
            with patch.object(workflow.requests, "post") as post:
                result = workflow.graph.invoke({"log": []})
        post.assert_not_called()
        self.assertEqual(result["articles"], candidates)
        self.assertEqual(result["selected_articles"], candidates)
        self.assertTrue(any("] select: 본선 5건 → 최종 5건" in line for line in result["log"]))
