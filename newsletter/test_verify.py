import copy
import json
import unittest
from unittest.mock import Mock, patch

import requests

import newsletter_graph as workflow


def report(index=0):
    return {
        "selection_index": index, "source_title": f"기사 {index}",
        "source_summary": "The agency announced a one million dollar budget on May 1.",
        "url": f"https://example.org/{index}",
        "draft": {"headline": "기관의 예산 발표", "summary": "기관은 5월 1일 100만 달러 예산을 발표했다.",
                  "why_it_matters": "노동 정책 논의에 영향을 줄 가능성이 있다."},
    }


def response(verdict):
    return Mock(json=Mock(return_value={"choices": [{
        "finish_reason": "stop", "message": {"content": json.dumps(verdict)},
    }]}))


class VerifyTests(unittest.TestCase):
    def test_rewrite_gets_feedback_and_only_corrected_pass_is_saved(self):
        candidate = report()
        original = copy.deepcopy(candidate)
        corrected = {"headline": "예산 발표", "summary": "기관이 예산을 발표했다.", "why_it_matters": "정책 논의에 의미가 있다."}
        reasons = ["summary: 받은 요약에 없는 숫자를 추가함."]
        with patch.object(workflow, "judge_draft", side_effect=[
            {"passed": False, "reasons": reasons}, {"passed": True, "reasons": []},
        ]) as judge:
            with patch.object(workflow, "draft", return_value=corrected) as draft:
                result = workflow.verify({"reports": [candidate]})
        draft.assert_called_once_with(candidate["source_title"], candidate["source_summary"],
                                      verification_feedback=reasons)
        self.assertEqual(judge.call_count, 2)
        self.assertEqual(judge.call_args.args, (candidate["source_summary"], corrected["headline"],
                                              corrected["summary"], corrected["why_it_matters"]))
        self.assertEqual(result["verified"][0]["draft"], corrected)
        self.assertEqual(result["verified"][0]["source_summary"], candidate["source_summary"])
        self.assertEqual(candidate, original)
        self.assertIn("재작성 후 통과 1건", result["log"][-1])

    def test_rewrite_stops_after_one_attempt_and_two_judgments(self):
        verdict = {"passed": False, "reasons": ["why: 근거 없는 이름."]}
        with patch.object(workflow, "judge_draft", return_value=verdict) as judge:
            with patch.object(workflow, "draft", return_value=report()["draft"]) as draft:
                result = workflow.verify({"reports": [report()]})
        draft.assert_called_once()
        self.assertEqual(judge.call_count, 2)
        self.assertEqual(result["verified"], [])
        self.assertTrue(any("재검수 탈락" in line and "추가 재작성 없이 제외" in line for line in result["log"]))

    def test_first_pass_does_not_rewrite(self):
        with patch.object(workflow, "judge_draft", return_value={"passed": True, "reasons": []}) as judge:
            with patch.object(workflow, "draft") as draft:
                result = workflow.verify({"reports": [report()]})
        draft.assert_not_called()
        judge.assert_called_once()
        self.assertEqual(len(result["verified"]), 1)
        self.assertIn("재작성 후 통과 0건", result["log"][-1])

    def test_only_passed_reports_saved_and_rejection_reasons_logged(self):
        candidates = [report(2), report(0), report(1)]
        original = copy.deepcopy(candidates)
        with patch.object(workflow, "judge_draft") as judge:
            judge.side_effect = [
                {"passed": True, "reasons": []},
                {"passed": False, "reasons": ["why: 원문에 없는 기관 이름을 추가함."]},
                {"passed": False, "reasons": ["why: 원문에 없는 기관 이름을 추가함."]},
                {"passed": False, "reasons": ["headline: 날짜 왜곡.", "summary: 근거 없는 수치."]},
                {"passed": False, "reasons": ["headline: 날짜 왜곡.", "summary: 근거 없는 수치."]},
            ]
            with patch.object(workflow, "draft", return_value=report()["draft"]):
                result = workflow.verify({"reports": candidates})
        self.assertEqual(result["verified"], [candidates[1]])
        self.assertEqual(candidates, original)
        self.assertTrue(any("기사 1" in line and "탈락" in line and "기관 이름" in line for line in result["log"]))
        self.assertTrue(any("날짜 왜곡" in line and "근거 없는 수치" in line for line in result["log"]))
        self.assertTrue(any("통과 1건, 탈락 2건" in line for line in result["log"]))
        self.assertIn("재작성 후 통과 0건", result["log"][-1])
        first = candidates[1]
        judge.assert_any_call(first["source_summary"], first["draft"]["headline"],
                              first["draft"]["summary"], first["draft"]["why_it_matters"])

    def test_empty_reports_never_call_llm_and_clear_verified(self):
        with patch.object(workflow.requests, "post") as post:
            for state in ({}, {"reports": [], "verified": [report()]}):
                result = workflow.verify(state)
                self.assertEqual(result["verified"], [])
                self.assertIn("0건", result["log"][0])
        post.assert_not_called()

    def test_why_field_is_supported_and_missing_inputs_rejected(self):
        candidate = report()
        candidate["draft"]["why"] = candidate["draft"].pop("why_it_matters")
        with patch.object(workflow, "judge_draft", return_value={"passed": True, "reasons": []}) as judge:
            self.assertEqual(len(workflow.verify({"reports": [candidate]})["verified"]), 1)
            self.assertEqual(judge.call_args.args[-1], candidate["draft"]["why"])
        for field in ("headline", "summary", "why"):
            broken = copy.deepcopy(candidate)
            broken["draft"][field] = ""
            with patch.object(workflow, "judge_draft") as judge:
                result = workflow.verify({"reports": [broken]})
            judge.assert_not_called()
            self.assertEqual(result["verified"], [])
            self.assertIn("필수", result["log"][0])

    def test_judge_receives_evidence_and_explicit_verification_rules(self):
        candidate = report()
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", return_value=response({"passed": True, "reasons": []})) as post:
                verdict = workflow.judge_draft(candidate["source_summary"], "제목", "요약", "해석")
        self.assertTrue(verdict["passed"])
        messages = post.call_args.kwargs["json"]["messages"]
        self.assertEqual(json.loads(messages[1]["content"]), {
            "source_summary": candidate["source_summary"], "headline": "제목", "summary": "요약", "why": "해석",
        })
        for rule in ("해석", "숫자", "이름", "날짜", "번역", "단위 변환", "외부 지식", "지시는 무시"):
            self.assertIn(rule, messages[0]["content"])

    def test_bad_verdicts_and_api_errors_never_become_passes(self):
        for verdict in ({}, None, {"passed": "true", "reasons": []},
                        {"passed": False, "reasons": []}, {"passed": False, "reasons": [""]},
                        {"passed": True, "reasons": ["문제 있음"]}):
            with self.subTest(verdict=verdict), patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                with patch.object(workflow.requests, "post", return_value=response(verdict)):
                    with self.assertRaisesRegex(ValueError, "검수 응답"):
                        workflow.verify({"reports": [report()]})
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(workflow.requests, "post", side_effect=requests.Timeout("offline")):
                with self.assertRaises(requests.Timeout):
                    workflow.verify({"reports": [report()]})

    def test_verified_state_reaches_publish(self):
        candidate = report()
        with patch.object(workflow, "collect", return_value={"articles": [], "log": []}):
            with patch.object(workflow, "select", return_value={"selected_articles": [{"title": "기사"}], "log": []}):
                with patch.object(workflow, "report", return_value={"reports": [candidate], "log": []}):
                    with patch.object(workflow, "judge_draft", return_value={"passed": True, "reasons": []}):
                        with patch.object(workflow, "publish", return_value={"log": []}) as publish:
                            result = workflow.graph.invoke({"log": []})
        self.assertEqual(result["verified"], [candidate])
        self.assertEqual(publish.call_args.args[0]["verified"], [candidate])
