"""도구 실행: 스키마 검사, 위험 도구 차단, 같은 호출 반복 차단, 직원·날짜·코드 확인 게이트.

모든 도구는 {ok, data?, error?, message}를 돌려주고 예외를 밖으로 던지지 않는다.
실행 상태(state)는 dict이며 SQLite에 그대로 저장된다.
"""
from __future__ import annotations

import re

import json
from pathlib import Path

from .. import config
from . import calc, documents, hr_data, schemas

LOCKED = {"request_human_input", "apply_hr_update"}  # 반복 호출 차단에서 제외


def new_state(request_text: str, ref_date: str) -> dict:
    issues = []
    if calc.detect_code_pressure(request_text):  # 실제 경위와 다른 코드를 원하는 표현 -> 처음부터 사람 확인 필요
        issues.append({"type": "false_code_risk", "message": calc.FALSE_CODE_WARNING, "resolved": False})
    return {"employee_id": None, "request_text": request_text, "ref_date": ref_date, "candidates": None,
            "risk_shown": False, "answers": [], "issues": issues, "final_loss_code": None, "final_resign_date": None,
            "call_cache": {}, "schema_errors": 0, "approved": False, "package": None, "preview": None,
            "documents": [], "warnings": [], "review_retry": 0, "review_issues": [], "active_ms": 0,
            "docs_ready": False}


def ok(data: dict, message: str) -> dict:
    return {"ok": True, "data": data, "message": message}


_CODE_RE = re.compile(r"\d{2}(?:-\d)?")


def _norm_code(v):
    """LLM이 코드에 태그·설명을 붙여 넘겨도("<span>11</span>", "23 (권고사직)") 코드만 꺼낸다(F6)."""
    if v is None:
        return v
    m = _CODE_RE.search(str(v))
    return m.group(0) if m else str(v).strip()


def err(code: str, message: str, data: dict | None = None) -> dict:
    r = {"ok": False, "error": {"code": code, "message": message}, "message": message}
    if data:
        r["data"] = data
    return r


class Registry:
    def __init__(self, store, runs_dir: Path | None = None):
        self.store = store
        self.runs_dir = Path(runs_dir or config.RUNS_DIR)

    # ------------------------------------------------------------ 공통 확인
    def _allowed_dates(self, state) -> set[str]:
        year = int(state["ref_date"][:4])
        texts = [state["request_text"]] + [a for a in state["answers"]]
        out: set[str] = set()
        for t in texts:
            out |= set(calc.extract_dates(t, year))
        return out

    def _need_employee(self, args, state):
        if not state["employee_id"]:
            return err("employee_not_confirmed",
                       "직원이 확정되지 않았습니다. find_employee로 1명이 확인되지 않으면 request_human_input으로 질문하세요.")
        if str(args.get("employee_id", "")).lower() != state["employee_id"].lower():
            return err("employee_mismatch", f"확정된 직원은 {state['employee_id']}입니다. 다른 사번은 쓸 수 없습니다.")
        return None

    def _issue(self, state, typ, message):
        if not any(i["type"] == typ for i in state["issues"]):
            state["issues"].append({"type": typ, "message": message, "resolved": False})

    def _open_issues(self, state):
        return [i for i in state["issues"] if not i["resolved"]]

    def _check_date(self, args, state, emp):
        d = args["resign_date"]
        try:
            calc.to_date(d)
        except ValueError:
            return err("bad_date", f"날짜 형식이 잘못되었습니다: {d}")
        if d not in self._allowed_dates(state):
            return err("date_not_in_request",
                       f"퇴사일 {d}는 요청문이나 담당자 답변에 없습니다. 날짜를 추측하지 말고 request_human_input으로 물으세요.")
        fin = state["final_resign_date"]
        if fin and d != fin:
            return err("date_not_confirmed", f"담당자가 확정한 퇴사일은 {fin}입니다.")
        hr = emp["hr_resign_date"]
        if hr and hr != d and not fin:
            msg = f"요청 퇴사일 {d}와 인사 DB 퇴사예정일 {hr}가 다릅니다."
            self._issue(state, "date_mismatch", msg)
            if self._open_issues(state):
                return err("needs_human", msg + " request_human_input으로 퇴사일을 확인하세요.")
        return None

    # ------------------------------------------------------------ 실행
    def execute(self, name: str, args, state: dict, run_id: str) -> dict:
        try:
            msg = schemas.validate_args(name, args)
            if msg:
                state["schema_errors"] += 1
                r = err("schema_error", msg)
                r["schema_error"] = True
                return r
            state["schema_errors"] = 0
            if name == "apply_hr_update":
                return self._apply(args, state, run_id)
            key = name + json.dumps({k: v for k, v in args.items() if k != "reason"},
                                    sort_keys=True, ensure_ascii=False)
            if name not in LOCKED and key in state["call_cache"] and not self._open_issues(state):
                prev = state["call_cache"][key]
                return {**prev, "repeat_warning": "반복 호출: 같은 입력이라 실행하지 않고 이전 결과를 돌려줍니다.",
                        "message": "같은 호출이 반복되어 이전 결과를 돌려줬습니다."}
            fn = getattr(self, "_t_" + name)
            r = fn(args, state, run_id)
            if r["ok"] and name not in LOCKED:
                state["call_cache"][key] = r
            if not state.get("risk_shown") and any(i["type"] == "false_code_risk" and not i["resolved"]
                                                   for i in state["issues"]):
                state["risk_shown"] = True
                r["risk_warning"] = calc.FALSE_CODE_WARNING + " request_human_input으로 담당자에게 알리고 멈추세요."
            return r
        except Exception as e:  # 예외는 루프 밖으로 던지지 않는다
            return err("tool_exception", f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------ 도구
    def _t_find_employee(self, args, state, run_id):
        found = hr_data.find_employees(args["query"], self.store)
        if len(found) == 1:
            state["employee_id"] = found[0]["employee_id"]
            state["candidates"] = None
            return ok({"count": 1, "employee": hr_data.summary(found[0])},
                      f"직원 확인: {found[0]['name']}({found[0]['employee_id']})")
        if not found:
            return ok({"count": 0, "candidates": [],
                       "note": "일치하는 직원이 없습니다. 추측하지 말고 request_human_input으로 사번을 물으세요."},
                      "일치하는 직원 없음")
        state["candidates"] = [hr_data.summary(e) for e in found]
        return ok({"count": len(found), "candidates": [hr_data.summary(e) for e in found],
                   "note": "동명이인 등 여러 명입니다. 추측하지 말고 request_human_input으로 누구인지 물으세요."},
                  f"후보 {len(found)}명 - 담당자 선택 필요")

    def _t_calc_leave_payout(self, args, state, run_id):
        e = self._need_employee(args, state)
        if e:
            return e
        emp = hr_data.get_employee(state["employee_id"], self.store)
        r = calc.calc_leave_payout(emp["monthly_ordinary_wage"], emp["leave"]["granted"], emp["leave"]["used"])
        return ok(r, f"미사용 연차 {r['unused_days']}일, 연차수당 {documents.won(r['amount'])}")

    def _t_calc_retirement(self, args, state, run_id):
        e = self._need_employee(args, state)
        if e:
            return e
        emp = hr_data.get_employee(state["employee_id"], self.store)
        e = self._check_date(args, state, emp)
        if e:
            return e
        plan = emp["retirement_plan"]
        if plan["type"] == "DC":
            r = calc.calc_dc_unpaid(plan["annual_wage_total"], plan["dc_paid"], args["resign_date"], state["ref_date"])
            r["plan_type"] = "DC"
            return ok(r, f"DC형 미납 부담금 {documents.won(r['unpaid'])}, 납입 기한 {r['due_date']}")
        r = calc.calc_severance_emp(emp, args["resign_date"])
        r["plan_type"] = plan["type"]
        return ok(r, f"퇴직금 {documents.won(r['amount'])}" + ("" if r["eligible"] else f" ({r['reason']})"))

    def _t_check_loss_code(self, args, state, run_id):
        args["input_code"] = _norm_code(args.get("input_code"))
        if args.get("input_code") and not state.get("program_code"):
            state["program_code"] = str(args["input_code"]).strip()  # 처음 받은 인사 프로그램 입력값을 고정(담당자 답변으로 덮어쓰지 않음)
        r = calc.check_loss_code(args["category"], args["input_code"])
        if r["needs_human"] and not state["final_loss_code"]:
            self._issue(state, "code_mismatch", r["note"])
        return ok(r, "상실사유 코드 일치" if r["match"] else
                  f"상실사유 코드 불일치(기대 {r['expected_code']}, 입력 {r['input_code'] or '없음'})")

    def _t_calc_loss_report_deadlines(self, args, state, run_id):
        e = self._need_employee(args, state)
        if e:
            return e
        emp = hr_data.get_employee(state["employee_id"], self.store)
        e = self._check_date(args, state, emp)
        if e:
            return e
        r = calc.calc_loss_report_deadlines(args["resign_date"], state["ref_date"], emp["report_status"])
        extra = f", 기한 초과 {len(r['overdue'])}건" if r["overdue"] else ""
        return ok(r, f"상실일 {r['loss_date']}, 신고 기한 계산 완료{extra}")

    def _t_get_offboarding_status(self, args, state, run_id):
        e = self._need_employee(args, state)
        if e:
            return e
        emp = hr_data.get_employee(state["employee_id"], self.store)
        un = [a["name"] for a in emp["accounts"] + emp["equipment"] if a["status"] != "회수완료"]
        d = {"handover_done": emp["handover_done"], "accounts": emp["accounts"], "equipment": emp["equipment"],
             "unreturned": un}
        return ok(d, f"미회수 {len(un)}건" + ("" if emp["handover_done"] else ", 인수인계 미완료"))

    def _t_request_human_input(self, args, state, run_id):
        # 실제 멈춤은 에이전트 루프가 처리한다. 여기서는 형식만 확인한다.
        return ok({"question": args["question"], "options": args.get("options", [])}, "담당자에게 질문")

    def _t_create_documents(self, args, state, run_id):
        e = self._need_employee(args, state)
        if e:
            return e
        emp = hr_data.get_employee(state["employee_id"], self.store)
        e = self._check_date(args, state, emp)
        if e:
            return e
        args["loss_code_input"] = _norm_code(args.get("loss_code_input"))
        if args.get("loss_code_input") and not state.get("program_code"):
            state["program_code"] = str(args["loss_code_input"]).strip()
        code = calc.check_loss_code(args["loss_category"], args["loss_code_input"])
        if code["needs_human"] and not state["final_loss_code"]:
            self._issue(state, "code_mismatch", code["note"])
        opens = self._open_issues(state)
        if opens:
            return err("unresolved_issue",
                       "미해결 확인 사항이 있어 문서를 만들 수 없습니다: " + " / ".join(i["message"] for i in opens)
                       + " request_human_input으로 담당자에게 먼저 확인하세요.")
        final = state["final_loss_code"] or args["loss_code_input"]
        state["doc_args"] = {"loss_category": args["loss_category"], "loss_code_input": args["loss_code_input"]}
        state["notice_note"] = args.get("notice_note", "")
        pkg, docs = self._make(emp, state, run_id, args["resign_date"], final)
        return ok({"documents": docs, "total": pkg["total"], "warnings": pkg["warnings"]},
                  f"문서 {len(docs)}종 생성, 경고 {len(pkg['warnings'])}건")

    def _make(self, emp, state, run_id, resign_date, final):
        da = state["doc_args"]
        program = state.get("program_code") or da["loss_code_input"]  # 처음 받은 인사 프로그램 입력값 기준으로 대조
        pkg = documents.build_package(emp, resign_date, state["ref_date"], da["loss_category"], program, final)
        pkg["program_code"] = program
        docs = documents.write_documents(self.runs_dir / run_id, pkg, emp, state.get("notice_note", ""))
        state.update(package=pkg, documents=docs, warnings=pkg["warnings"], docs_ready=True)
        state["preview"] = self.build_preview(pkg)
        return pkg, docs

    def rebuild(self, state, run_id, resign_date=None, final_code=None):
        """승인 단계에서 담당자가 값을 고치면 바뀐 값으로 계산·문서·미리보기를 다시 만든다."""
        emp = hr_data.get_employee(state["employee_id"], self.store)
        pkg = state["package"]
        if resign_date:
            state["final_resign_date"] = resign_date
        if final_code:
            state["final_loss_code"] = final_code
        return self._make(emp, state, run_id, resign_date or pkg["resign_date"], final_code or pkg["final_code"])

    def build_preview(self, pkg: dict) -> dict:
        cur = hr_data.current_view(self.store, pkg["employee_id"])
        changes = {
            "재직상태": {"before": cur["재직상태"], "after": "퇴사"},
            "퇴사일": {"before": cur["퇴사일"], "after": pkg["resign_date"]},
            "상실사유 코드": {"before": cur["상실사유 코드"], "after": pkg["final_code"]},
            "정산액": {"before": cur["정산액"], "after": pkg["total"]},
        }
        return {"employee_id": pkg["employee_id"], "changes": changes, "warnings": list(pkg["warnings"]),
                "code_review": self.code_review(pkg), "code_labels": dict(calc.CODE_LABELS)}

    @staticmethod
    def code_review(pkg: dict) -> dict:
        """승인 화면용 코드 설명(왜 이 코드인지, 무엇으로 고쳐야 하는지)."""
        c = pkg["code"]
        final, expected = pkg["final_code"], c["expected_code"]
        misconduct = c["category"] == "misconduct"
        ok_final = (final in calc.MISCONDUCT_SUB) if misconduct else (final == expected)
        program_code = pkg.get("program_code") or c["input_code"] or None  # 요청·인사 프로그램에 원래 들어 있던 코드
        program_label = (calc.CODE_LABELS.get(program_code, "(원문 미확인)") if program_code else None)
        corrected = bool(program_code) and program_code != final
        if ok_final and c["match"]:
            reason = f"퇴사 경위({c['category_label']})의 기대 코드({expected})와 입력 코드({c['input_code']})가 일치합니다."
        elif ok_final:
            reason = (f"인사 프로그램에 입력된 코드({program_code}, {program_label})를 경위에 맞게 코드({final})로 바로잡았습니다. "
                      f"반영 시 코드({final})로 바뀝니다." if program_code else
                      f"입력된 코드가 없어 담당자가 경위에 맞는 코드({final})로 확정했습니다.")
        else:
            reason = (f"확정 코드({final})가 퇴사 경위({c['category_label']})의 기대 코드({expected})와 다릅니다. "
                      "사실과 다른 코드로 신고하면 허위 신고 위험이 있습니다.")
        hint = "" if ok_final else f"실제 경위에 맞는 코드({expected})로 고치세요."
        exp_label = c["category_label"] if misconduct else calc.CODE_LABELS.get(expected, "(원문 미확인)")
        return {"final_code": final, "final_label": calc.CODE_LABELS.get(final, "(원문 미확인)"),
                "expected_code": expected, "expected_label": exp_label, "category_label": c["category_label"],
                "match": ok_final, "needs_human": (not ok_final) or c["needs_human"],
                "program_code": program_code, "program_label": program_label, "corrected": corrected,
                "reason": reason, "edit_hint": hint}

    def _apply(self, args, state, run_id):
        if not state["approved"]:
            return err("approval_required", "승인 전 실행 불가: 담당자 승인 뒤에만 반영할 수 있습니다.")
        pv = state["preview"]
        if not pv:
            return err("no_preview", "승인한 미리보기가 없습니다.")
        ch = pv["changes"]
        if (args["employee_id"] != pv["employee_id"] or args["resign_date"] != ch["퇴사일"]["after"]
                or args["loss_code"] != ch["상실사유 코드"]["after"]):
            return err("preview_mismatch", "승인한 미리보기와 반영하려는 값이 다릅니다. 반영을 거부합니다.")
        try:
            view = hr_data.apply_hr_update(self.store, run_id, pv["employee_id"], ch)
        except ValueError as e:
            return err("apply_rejected", str(e))
        return ok({"hr": view}, f"인사·급여 시스템 반영 완료({pv['employee_id']})")
