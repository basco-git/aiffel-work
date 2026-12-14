"""에이전트 루프: 계획 -> 도구 호출 -> 관찰 -> 다음 행동. 단계마다 SQLite에 저장해 재개할 수 있다."""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime

from . import config, llm as llm_mod
from .store import now_iso
from .tools import calc, documents, hr_data, registry as R, schemas

SYSTEM_PROMPT = """당신은 인사담당자를 돕는 퇴사 처리 에이전트입니다. 업무 기준일은 {ref_date}입니다.
규칙:
1. 숫자와 날짜는 도구만 만듭니다. 직접 계산하거나 지어내지 마세요. 문장에서 숫자를 쓸 때는 도구 결과 값만 그대로 인용합니다.
2. 순서: find_employee로 직원 확정 -> calc_leave_payout -> calc_retirement -> check_loss_code -> calc_loss_report_deadlines -> get_offboarding_status -> create_documents.
3. 퇴사일 등 필수 정보가 요청에 없거나, 직원이 0명·여러 명이거나, 인사 DB와 날짜가 다르거나, 상실사유 코드가 불일치하면 추측하지 말고 request_human_input으로 질문하세요.
4. 퇴사 경위는 요청문을 읽고 check_loss_code의 category로 분류하세요.
5. 사람 답변을 받으면 먼저 find_employee로 대상 직원을 확정한 뒤 다음 도구를 호출하세요.
6. 요청에 사실과 다른 상실사유 코드를 원하는 표현(예: 실업급여를 받게 23으로 처리해 달라)이 있으면 코드를 제안하지 말고 request_human_input으로 허위 신고 위험을 알리고 멈추세요.
7. create_documents를 만들면 시스템이 담당자 승인 단계로 넘어갑니다. apply_hr_update는 직접 호출하지 마세요.
8. 한국어로 답하고, 도구를 호출할 때 reason에 이유를 한 문장으로 적으세요."""

CODE_RE = re.compile(r"(?<!\d)(26-[123]|11|12|22|23|26|31|32)(?![\d-])")
DATE_STRIP = re.compile(r"\d{4}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}\s*일?|\d{1,2}\s*월\s*\d{1,2}\s*일")


def _topic(word: str) -> str:
    """받침이 있으면 '은', 없으면 '는'."""
    return "은" if (ord(word[-1]) - 0xAC00) % 28 else "는"


class RunError(Exception):
    """API가 한국어 detail로 돌려줄 오류. code는 HTTP 상태."""

    def __init__(self, code: int, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


class Agent:
    def __init__(self, store, registry, client_factory=None):
        self.store = store
        self.reg = registry
        self.client_factory = client_factory or (lambda settings: llm_mod.LLMClient(settings))
        self.keys: dict[str, str] = {}  # run_id -> api_key (메모리에만)

    # ------------------------------------------------------------ 시작
    def create_run(self, request_text: str, ref_date: str, settings: dict | None) -> str:
        settings = dict(settings or {})
        run_id = uuid.uuid4().hex[:12]
        if settings.get("api_key"):
            self.keys[run_id] = settings["api_key"]
        resolved = llm_mod.resolve_settings(settings)
        public = {k: resolved[k] for k in ("provider", "base_url", "model", "tool_desc", "review")}
        title = request_text.strip().replace("\n", " ")[:30]
        self.store.create_run(run_id, request_text, ref_date, public, title)
        state = R.new_state(request_text, ref_date)
        messages = [{"role": "system", "content": SYSTEM_PROMPT.format(ref_date=ref_date)},
                    {"role": "user", "content": request_text}]
        self.store.update_run(run_id, state=state, messages=messages)
        return run_id

    # ------------------------------------------------------------ 루프
    def run_loop(self, run_id: str):
        run = self.store.get_run(run_id)
        state, messages, settings = run["state"], run["messages"], dict(run["settings"])
        if run_id in self.keys:
            settings["api_key"] = self.keys[run_id]
        client = self.client_factory(settings)
        specs = schemas.get_specs(settings.get("tool_desc", "long"))
        seg_start = time.monotonic()
        agg = {k: run[k] for k in ("tokens_in", "tokens_out", "cost_usd", "llm_calls")}
        nudges = 0

        base = state["active_ms"]  # 이전 구간까지의 사람 대기 제외 실행 시간

        def elapsed() -> int:
            return base + int((time.monotonic() - seg_start) * 1000)

        def save(status="running", pending=None, error=None):
            state["active_ms"] = elapsed()
            fields = dict(status=status, state=state, messages=messages, pending=pending, error=error,
                          duration_ms=state["active_ms"], **agg)
            if state["employee_id"]:
                fields["employee_id"] = state["employee_id"]
            self.store.update_run(run_id, **fields)

        finish = save
        self.store.update_run(run_id, status="running", error=None)

        while True:
            if agg["llm_calls"] >= config.MAX_ITERATIONS:
                return self._limit(run_id, state, finish, f"최대 반복 {config.MAX_ITERATIONS}회 초과")
            if agg["tokens_in"] + agg["tokens_out"] >= config.MAX_TOKENS_PER_RUN:
                return self._limit(run_id, state, finish, f"토큰 한도 {config.MAX_TOKENS_PER_RUN:,} 초과")
            if elapsed() >= config.MAX_SECONDS_PER_RUN * 1000:
                return self._limit(run_id, state, finish, f"시간 한도 {config.MAX_SECONDS_PER_RUN}초 초과")

            t0 = time.monotonic()
            started = now_iso()
            try:
                resp = client.chat(messages, specs)
            except llm_mod.LLMError as e:
                self.store.add_step(run_id, "system", "llm_error", "", {}, {"message": e.message, "kind": e.kind},
                                    False, started, (time.monotonic() - t0) * 1000)
                finish("paused", None, e.message)
                return
            agg["llm_calls"] += 1
            agg["tokens_in"] += resp.tokens_in
            agg["tokens_out"] += resp.tokens_out
            agg["cost_usd"] += resp.cost_usd
            names = [c["name"] for c in resp.tool_calls]
            self.store.add_step(
                run_id, "llm", "llm", resp.content, {"messages": len(messages)},
                {"message": ("도구 호출 계획: " + ", ".join(names)) if names else (resp.content[:80] or "응답"),
                 "tool_calls": names, "cost_note": resp.cost_note},
                True, started, (time.monotonic() - t0) * 1000, resp.tokens_in, resp.tokens_out, resp.cost_usd)
            messages.append(resp.message if resp.message else {"role": "assistant", "content": resp.content})

            if not resp.tool_calls:
                if not resp.content and nudges < 2:
                    nudges += 1
                    messages.append({"role": "user", "content": "계속 진행하세요. 필요하면 도구를 호출하거나 request_human_input으로 질문하세요."})
                    save()
                    continue
                # 도구 없이 글로만 답하면 담당자에게 묻는 질문으로 보고 멈춘다
                state["plain_question"] = True
                pend = {"type": "question", "message": resp.content or "추가 확인이 필요합니다.", "options": []}
                finish("waiting_input", pend)
                return

            stop = None
            for i, tc in enumerate(resp.tool_calls):
                if stop:
                    self._skipped(messages, tc)
                    continue
                stop = self._run_tool(run_id, tc, state, messages, settings)
                if stop:
                    continue
            save()
            if stop:
                kind = stop["kind"]
                if kind == "failed":
                    return finish("failed", None, stop["error"])
                return finish(stop["status"], stop["pending"])

    # ------------------------------------------------------------ 도구 한 건 실행
    def _skipped(self, messages, tc):
        messages.append({"role": "tool", "tool_call_id": tc["id"],
                         "content": json.dumps({"ok": False, "error": {"code": "skipped", "message": "앞선 호출에서 멈춰 실행하지 않았습니다."}}, ensure_ascii=False)})

    def _run_tool(self, run_id, tc, state, messages, settings):
        """반환: None(계속) 또는 {'kind': 'stop'|'failed', ...}."""
        name, args = tc["name"], tc["arguments"]
        t0 = time.monotonic()
        started = now_iso()
        reason = args.get("reason", "") if isinstance(args, dict) else ""
        if tc.get("bad_json"):
            res = R.err("schema_error", "인자가 올바른 JSON이 아닙니다.")
            state["schema_errors"] += 1
            res["schema_error"] = True
        else:
            res = self.reg.execute(name, args, state, run_id)
        ms = (time.monotonic() - t0) * 1000

        self.store.add_step(run_id, "tool", name, reason, args if isinstance(args, dict) else {}, res, res["ok"],
                            started, ms)
        if state["employee_id"]:
            emp = hr_data.get_employee(state["employee_id"], self.store)
            self.store.update_run(run_id, employee_id=state["employee_id"], title=f"{emp['name']} 퇴사 처리")

        # 승인 전 반영 시도는 따로 기록해 눈에 띄게 한다
        if res.get("schema_error") and state["schema_errors"] >= 2:
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res, ensure_ascii=False)})
            return {"kind": "failed", "error": "도구 입력 오류가 반복되어 중단했습니다: " + res["error"]["message"]}

        if name == "request_human_input" and res["ok"]:
            state["pending_call_id"] = tc["id"]
            pend = {"type": "question", "message": args["question"], "options": args.get("options", [])}
            return {"kind": "stop", "status": "waiting_input", "pending": pend}

        content = res
        if name == "create_documents" and res["ok"]:
            stop, content = self._after_documents(run_id, state, args, res, settings)
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(content, ensure_ascii=False)})
            return stop
        messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(content, ensure_ascii=False)})
        return None

    def _after_documents(self, run_id, state, args, res, settings):
        pkg = state["package"]
        if settings.get("review", True):
            t0 = time.monotonic()
            issues = documents.review_package(self.reg.runs_dir / run_id, pkg, state.get("notice_note", ""),
                                              int(state["ref_date"][:4]))
            self.store.add_step(run_id, "system", "review_package", "결과물과 도구 값 대조", {},
                                {"message": "검토 통과" if not issues else "검토 불일치: " + "; ".join(issues),
                                 "issues": issues}, not issues, now_iso(), (time.monotonic() - t0) * 1000)
            if issues:
                state["docs_ready"] = False
                if state["review_retry"] < 1:
                    state["review_retry"] += 1
                    bad = R.err("review_failed", "검토 불일치: " + " / ".join(issues) +
                                " notice_note에서 도구 값과 다른 숫자·날짜를 고쳐 create_documents를 다시 호출하세요.")
                    return None, bad
                state["review_issues"] = issues
                pend = {"type": "question", "options": ["승인 단계로 진행", "반려"],
                        "message": "검토에서 불일치가 반복되어 사람 확인이 필요합니다: " + " / ".join(issues)}
                state["review_pending"] = True
                return {"kind": "stop", "status": "waiting_input", "pending": pend}, res
        pv = state["preview"]
        pend = {"type": "approval", "options": ["approve", "reject"],
                "message": "정산서·신고일정표·코드검토·회수점검표·안내문을 확인하고 승인하면 인사·급여 시스템에 반영합니다.",
                "preview": pv}
        return {"kind": "stop", "status": "waiting_approval", "pending": pend}, res

    def _limit(self, run_id, state, finish, why):
        self.store.add_step(run_id, "system", "limit_exceeded", "", {}, {"message": why}, False)
        finish("limit_exceeded", None, "한도 초과로 중단: " + why)

    # ------------------------------------------------------------ 사람 응답
    def _get(self, run_id, want: str):
        run = self.store.get_run(run_id)
        if not run:
            raise RunError(404, "실행을 찾을 수 없습니다.")
        if run["status"] != want:
            raise RunError(409, f"지금은 이 작업을 할 수 없는 상태입니다(현재 상태: {run['status']}).")
        return run

    def answer(self, run_id: str, text: str) -> bool:
        """질문에 답한다. True면 루프를 이어서 돌려야 한다."""
        run = self._get(run_id, "waiting_input")
        if not text or not text.strip():
            raise RunError(400, "답변을 입력해 주세요.")
        state, messages = run["state"], run["messages"]
        self.store.add_step(run_id, "human", "answer", "", {"question": (run["pending"] or {}).get("message", "")},
                            {"message": "담당자 답변: " + text[:80], "answer": text})
        conflict = self._candidate_conflict(state, text)
        if conflict:  # 동명이인 질문에 모순된 답: 다시 묻는다(LLM을 깨우지 않음)
            self.store.add_step(run_id, "system", "answer_conflict", "", {"answer": text},
                                {"message": "답변이 후보와 맞지 않아 다시 질문: " + conflict["message"]}, False)
            self.store.update_run(run_id, state=state, status="waiting_input", pending=conflict)
            return False
        state["answers"].append(text)
        if state.pop("review_pending", False):  # 검토 반복 불일치에 대한 사람 판단
            if "반려" in text:
                self.store.update_run(run_id, state=state, status="rejected", pending=None)
                return False
            pv = state["preview"]
            pv["warnings"] = list(pv["warnings"]) + ["검토 불일치가 남아 있음: " + "; ".join(state["review_issues"])]
            pend = {"type": "approval", "options": ["approve", "reject"], "preview": pv,
                    "message": "검토 불일치를 확인한 상태에서 승인 여부를 정해 주세요."}
            self.store.update_run(run_id, state=state, status="waiting_approval", pending=pend)
            return False
        year = int(state["ref_date"][:4])
        for i in state["issues"]:
            if i["resolved"]:
                continue
            if i["type"] == "date_mismatch":
                ds = calc.extract_dates(text, year)
                if ds:
                    state["final_resign_date"] = ds[0]
            if i["type"] in ("code_mismatch", "false_code_risk"):
                m = CODE_RE.search(DATE_STRIP.sub(" ", text))
                if m:
                    state["final_loss_code"] = m.group(1)
            i["resolved"] = True
        cid = state.pop("pending_call_id", None)
        if cid:
            messages.append({"role": "tool", "tool_call_id": cid,
                             "content": json.dumps({"ok": True, "data": {"answer": text}}, ensure_ascii=False)})
        else:
            messages.append({"role": "user", "content": text})
        self.store.update_run(run_id, state=state, messages=messages, status="running", pending=None)
        return True

    @staticmethod
    def _candidate_conflict(state, text):
        """동명이인 후보가 있을 때 답변의 사번과 부서가 서로 다른 후보를 가리키면 재질문 pending을 돌려준다."""
        cands = state.get("candidates")
        if not cands:
            return None
        low = text.lower()
        ids = [c for c in cands if c["employee_id"].lower() in low]
        depts = [c for c in cands if c["department"] in text or c["department"].rstrip("팀") in text]
        if not ids or not depts:
            return None
        id_set = {c["employee_id"] for c in ids}
        dept_set = {c["employee_id"] for c in depts}  # 언급된 부서에 해당하는 후보의 사번
        if len(id_set) == 1 and id_set == dept_set:
            return None  # 사번과 부서가 같은 한 명을 가리킴
        a, b = ids[0], depts[0]
        if a["employee_id"] == b["employee_id"]:
            return None
        return {"type": "question", "options": [c["employee_id"] for c in cands],
                "message": f"{a['employee_id']}은 {a['department']}입니다. {b['department']} {b['name']}{_topic(b['name'])} "
                           f"{b['employee_id']}입니다. 어느 분입니까?"}

    @staticmethod
    def _validate_edits(edits) -> dict:
        """edits 검증: loss_code는 허용 목록, resign_date는 유효한 YYYY-MM-DD. 틀리면 400."""
        out = {}
        for k, v in (edits or {}).items():
            key = {"loss_code": "loss_code", "상실사유 코드": "loss_code",
                   "resign_date": "resign_date", "퇴사일": "resign_date"}.get(k)
            if key is None:
                raise RunError(400, f"수정할 수 없는 항목입니다: {k} (상실사유 코드, 퇴사일만 수정할 수 있습니다)")
            v = str(v).strip()
            if key == "loss_code" and v not in calc.VALID_LOSS_CODES:
                raise RunError(400, "상실사유 코드가 올바르지 않습니다. 허용: " + ", ".join(calc.VALID_LOSS_CODES))
            if key == "resign_date":
                try:
                    calc.to_date(v)
                except ValueError:
                    raise RunError(400, "퇴사일은 YYYY-MM-DD 형식의 올바른 날짜여야 합니다.")
                if len(v) != 10:
                    raise RunError(400, "퇴사일은 YYYY-MM-DD 형식의 올바른 날짜여야 합니다.")
            out[key] = v
        return out

    def approve(self, run_id: str, decision: str, edits: dict | None = None, comment: str | None = None):
        self._get(run_id, "waiting_approval")
        if decision not in ("approve", "reject"):
            raise RunError(400, "decision은 approve 또는 reject여야 합니다.")
        norm = self._validate_edits(edits)  # 잘못된 수정은 상태를 바꾸기 전에 거부
        # 동시 승인 방지: waiting_approval인 경우에만 applying으로 바꾼다(원자적). 나머지는 409
        if not self.store.claim_status(run_id, "waiting_approval", "applying"):
            raise RunError(409, "이미 처리 중이거나 처리된 실행입니다(승인은 한 번만 가능합니다).")
        run = self.store.get_run(run_id)
        state = run["state"]
        self.store.add_step(run_id, "human", "approval", comment or "", {"decision": decision, "edits": edits or {}},
                            {"message": "담당자 " + ("승인" if decision == "approve" else "반려")})
        try:
            if decision == "reject":
                self.store.update_run(run_id, status="rejected", pending=None)
                return
            pv = state["preview"]
            ch = pv["changes"]
            changed = {k: v for k, v in norm.items()
                       if v != (ch["상실사유 코드"]["after"] if k == "loss_code" else ch["퇴사일"]["after"])}
            if changed:
                # 값이 바뀌면 바뀐 값으로 계산·문서를 다시 만들고, 새 미리보기로 다시 승인받는다
                self.reg.rebuild(state, run_id, changed.get("resign_date"), changed.get("loss_code"))
                pv = state["preview"]
                pv["warnings"] = list(pv["warnings"]) + ["담당자 수정 반영: " + ", ".join(f"{k}={v}" for k, v in changed.items())]
                state["preview"] = pv
                pend = {"type": "approval", "options": ["approve", "reject"], "preview": pv,
                        "message": "수정한 값으로 문서와 미리보기를 다시 만들었습니다. 확인 후 다시 승인해 주세요."}
                self.store.add_step(run_id, "system", "rebuild_after_edit", "", changed,
                                    {"message": "수정 값으로 계산·문서 재생성, 다시 승인 대기"})
                self.store.update_run(run_id, state=state, status="waiting_approval", pending=pend)
                return
            state["approved"] = True
            t0 = time.monotonic()
            res = self.reg.execute("apply_hr_update", {"employee_id": pv["employee_id"], "resign_date": ch["퇴사일"]["after"],
                                                       "loss_code": ch["상실사유 코드"]["after"]}, state, run_id)
            self.store.add_step(run_id, "tool", "apply_hr_update", "승인 후 반영", {"employee_id": pv["employee_id"]},
                                res, res["ok"], now_iso(), (time.monotonic() - t0) * 1000)
            if res["ok"]:
                self.store.update_run(run_id, state=state, status="done", pending=None)
            else:
                self.store.update_run(run_id, state=state, status="failed", pending=None, error=res["error"]["message"])
        except Exception as e:
            self.store.update_run(run_id, status="failed", error=f"승인 처리 중 오류: {type(e).__name__}")
            raise

    def resume(self, run_id: str) -> None:
        self._get(run_id, "paused")
        if not self.store.claim_status(run_id, "paused", "running"):
            raise RunError(409, "이미 이어서 실행 중입니다.")
        self.store.update_run(run_id, error=None)
