"""가짜 LLM: 정해진 응답(도구 호출 묶음 또는 글)을 차례로 내놓는다."""
import json
import itertools

from app.llm import LLMResponse

_ids = itertools.count(1)


def call(name, **args):
    return {"name": name, "arguments": args}


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)  # 각 원소: 글(str) 또는 [call(...), ...]
        self.seen = []

    def chat(self, messages, tools=None):
        self.seen.append(len(messages))
        step = self.script.pop(0)
        if isinstance(step, str):
            return LLMResponse(content=step, message={"role": "assistant", "content": step},
                               tokens_in=100, tokens_out=20)
        calls = [{"id": f"c{next(_ids)}", "name": c["name"], "arguments": c["arguments"], "bad_json": False}
                 for c in step]
        msg = {"role": "assistant", "content": "", "tool_calls": [
            {"id": c["id"], "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
            for c in calls]}
        return LLMResponse(content="", tool_calls=calls, message=msg, tokens_in=100, tokens_out=20)


def s1_script(emp="E001", date="2026-12-31", code="11", cat="personal_voluntary", note="그동안 수고하셨습니다."):
    return [
        [call("find_employee", query=emp, reason="직원 확인")],
        [call("calc_leave_payout", employee_id=emp), call("calc_retirement", employee_id=emp, resign_date=date)],
        [call("check_loss_code", category=cat, input_code=code),
         call("calc_loss_report_deadlines", employee_id=emp, resign_date=date),
         call("get_offboarding_status", employee_id=emp)],
        [call("create_documents", employee_id=emp, resign_date=date, loss_category=cat, loss_code_input=code,
              notice_note=note)],
    ]
