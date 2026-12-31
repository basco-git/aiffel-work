"""
HR 인사평가 Human-in-the-Loop (HITL) 에이전트 — LangGraph + SqliteSaver

핵심 설계:
1. 정량 KPI는 코드가 결정적으로 계산하고, 정성 MBO/OKR·업무기록·피어리뷰·1·2차 소견은 LLM이 구조화 출력으로 종합 판정한다.
2. 되돌릴 수 없는 단계(최종 등급 확정 및 HR/급여 시스템 반영·통보) 바로 앞에 멈춤 게이트(gate)와 사람 확인 노드(review)를 둔다.
3. review 노드 안에서는 LLM 호출이나 외부 반영을 절대 수행하지 않는다(재개 시 노드 재실행 안전성 보장).
4. 공정성 가드레일:
   - 일반 1·2차 평가자는 최종 등급 직접 수정 불가 (대표자/연봉 결정권자만 가능)
   - ±1단계 수정: 30자 이상(잡플래닛 기준) + LLM 사유 타당성 검증 통과 시 즉시 반영
   - ±2단계 이상 수정: 직접 반영 차단 → 30자 이상 타당성 검증 후 '다시 판정(re_evaluate)'으로만 허용 (최대 2회 상한, 초과 시 인사위원회 보류 이관)
   - 모든 결정은 불변 감사 로그(Audit Log)에 기록
5. 체크포인터는 SqliteSaver를 사용해 서버를 재시작해도 승인 대기 건이 유지된다.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional, TypedDict

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field, field_validator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RUNTIME_DIR = DATA_DIR / "runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")

CHECKPOINT_DB_PATH = RUNTIME_DIR / "checkpoints.sqlite"
HR_STORE_DB_PATH = RUNTIME_DIR / "hr_store.sqlite"

GRADE_TO_NUM = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}
NUM_TO_GRADE = {5: "S", 4: "A", 3: "B", 2: "C", 1: "D"}

MIN_REASON_LENGTH = 30   # 잡플래닛 기업리뷰 최소 글자 수 기준
MAX_RE_EVAL = 2          # 다시 판정 최대 허용 횟수
RECURSION_LIMIT = 20     # LangGraph 무한 루프 방지 상한

EVAL_POLICY = """[페이플로우(PayFlow) 반기 인사평가 기준표]
1. 등급 체계 (5단계):
   - S (최우수): 정량 KPI 125% 이상 또는 전사 핵심 매출/비용/안정성에 대체 불가한 압도적 기여.
   - A (우수): 정량 KPI 105% 이상 및 MBO/OKR·협업 전반이 직무 기대치를 명확히 상회.
   - B (보통/기대 부합): 정량 KPI 85~104% 수준, 맡은 역할과 OKR을 안정적으로 수행.
   - C (미흡): 정량 KPI 70~84% 수준 또는 주요 목표/협업 일부 미달.
   - D (부진/PIP 검토): 정량 KPI 70% 미만 또는 반복 장애·심각한 업무 미준수·징계 이력.

2. 공정성 원칙:
   - 정량 KPI(코드 계산)와 정성 MBO/OKR·동료 피어리뷰·1·2차 평가자 소견을 종합하되,
     업무와 무관한 사유(회식 불참, 개인적 감정 등)로 인한 1차 평가자의 저평가는 편향(bias)으로 표시하고 객관적 실적과 피어리뷰를 우선한다.
   - 1차 평가자와 2차 평가자의 의견이 크게 충돌하거나, 피어리뷰가 부족하거나, 외부 규제·환경 변수로 판단이 모호하면 sure=False로 표시한다.
   - 결정권자의 추가 보완 맥락(재판정 지시)이 주어지면, 기존 데이터와 보완 맥락을 함께 고려해 기준표에 따라 다시 판정한다.
"""


# ──────────────────────────────────────────────
# Pydantic 구조화 출력 스키마
# ──────────────────────────────────────────────

class EvalJudgment(BaseModel):
    """LLM이 반환하는 구조화 평가 결과."""
    grade: Literal["S", "A", "B", "C", "D"] = Field(description="기준표에 따른 최종 종합 등급")
    okr_score: int = Field(description="MBO/OKR·업무기록·피어리뷰 기반 정성 점수 (0~100 사이 정수)")
    report_summary: str = Field(description="최종 결정권자가 10초 안에 판단할 수 있는 2~3문장 핵심 요약 리포트")
    evidence: list[str] = Field(description="실제 직원 데이터에서 인용한 핵심 근거 3~4개")
    bias_or_conflict_flag: bool = Field(
        description="상사 편향 의심(업무 무관 감점, KPI·피어리뷰와 상사 평가 괴리) 또는 1·2차 평가자 간 중대한 의견 충돌이 감지되면 True"
    )
    bias_or_conflict_detail: str = Field(description="편향 또는 충돌이 감지된 구체적 이유. 없으면 '특이사항 없음'")
    sure: bool = Field(
        description="주어진 데이터와 기준표만으로 등급 판정이 분명하면 True. 데이터 결측, 외부 규제 변수, 상충 근거 등으로 사람이 꼭 봐야 하면 False"
    )

    @field_validator("okr_score", mode="before")
    @classmethod
    def clamp_okr_score(cls, v):
        try:
            iv = int(round(float(v)))
        except Exception:
            iv = 75
        return max(0, min(100, iv))


class ReasonValidity(BaseModel):
    """결정권자의 수정/재판정 사유 타당성 검증 결과."""
    is_valid: bool = Field(
        description="사유가 업무 사실, 시장/기업 외부 변수, 협업 기여, 데이터 누락 보완 등 합리적이고 객관적인 근거를 담고 있으면 True. '그냥', '느낌상', '친분', '마음에 안 듦' 등 비객관적·자의적·동어반복 사유면 False"
    )
    feedback: str = Field(description="타당성 판정 결과와 반려 시 어떤 근거가 보완되어야 하는지 1~2문장 설명")


# ──────────────────────────────────────────────
# LLM 생성 팩토리 (Claude 기본 + OpenAI 선택 가능)
# ──────────────────────────────────────────────

def get_llm(provider: Optional[str] = None, model: Optional[str] = None):
    selected_provider = (provider or os.getenv("LLM_PROVIDER", "anthropic")).strip().lower()
    if selected_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        model_name = model or os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001")
        return ChatAnthropic(model=model_name, temperature=0, timeout=60, max_retries=3)
    elif selected_provider == "openai":
        from langchain_openai import ChatOpenAI
        model_name = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        return ChatOpenAI(model=model_name, temperature=0, timeout=60, max_retries=3)
    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {selected_provider}")


# ──────────────────────────────────────────────
# 결정적 계산 & 멈춤 기준 (코드)
# ──────────────────────────────────────────────

def compute_quantitative_metrics(emp: dict) -> dict:
    """정량 KPI 달성률, 기준선 등급, 객관적 데이터 플래그를 코드로 계산한다."""
    kpi_items = emp.get("kpi_items", [])
    if kpi_items:
        total_weight = sum(item["weight"] for item in kpi_items) or 1.0
        kpi_score = round(
            sum((item["actual"] / item["target"]) * 100.0 * (item["weight"] / total_weight) for item in kpi_items),
            1,
        )
    else:
        kpi_score = 0.0

    if kpi_score >= 125.0:
        kpi_grade = "S"
    elif kpi_score >= 105.0:
        kpi_grade = "A"
    elif kpi_score >= 85.0:
        kpi_grade = "B"
    elif kpi_score >= 70.0:
        kpi_grade = "C"
    else:
        kpi_grade = "D"

    g1 = emp["eval_1st"]["suggested_grade"]
    g2 = emp["eval_2nd"]["suggested_grade"]
    eval_1_2_gap = abs(GRADE_TO_NUM[g1] - GRADE_TO_NUM[g2])
    kpi_vs_1st_gap = abs(GRADE_TO_NUM[kpi_grade] - GRADE_TO_NUM[g1])
    peer_count = len(emp.get("peer_reviews", []))

    return {
        "kpi_score": kpi_score,
        "kpi_grade": kpi_grade,
        "eval_1_2_gap": eval_1_2_gap,
        "kpi_vs_1st_gap": kpi_vs_1st_gap,
        "peer_count": peer_count,
        "special_status": emp.get("special_status", "정규"),
        "prev_grade": emp.get("prev_grade", "B"),
        "disciplinary_action": emp.get("attendance", {}).get("disciplinary_action", False),
    }


def stop_reasons(emp: dict, metrics: dict, judgment: dict, enabled_rules: Optional[set[str]] = None) -> list[str]:
    """
    멈춤 기준을 코드로 계산해 걸린 이유 목록을 반환한다.
    enabled_rules로 개별 기준을 켜고 끌 수 있어 evaluate.py에서 기준 조합별 미탐/오탐 비교에 사용한다.
    """
    rules = enabled_rules or {
        "extreme_grade",
        "evaluator_conflict",
        "data_or_ai_uncertainty",
        "special_or_jump",
    }
    reasons: list[str] = []
    ai_grade = judgment["grade"]

    # 기준 1: 극단 등급 (S: 핵심보상·승진 / D: PIP·불이익 처분)
    if "extreme_grade" in rules and ai_grade in ("S", "D"):
        tag = "핵심 보상·승진 직결" if ai_grade == "S" else "불이익 처분·PIP 직결"
        reasons.append(f"극단 등급({ai_grade}) — {tag}")

    # 기준 2: 평가자 의견 충돌 또는 상사 편향(KPI 대비 1차 과도 괴리)
    if "evaluator_conflict" in rules:
        if metrics["eval_1_2_gap"] >= 2:
            g1, g2 = emp["eval_1st"]["suggested_grade"], emp["eval_2nd"]["suggested_grade"]
            reasons.append(f"1·2차 평가자 의견 충돌 ({g1} vs {g2}, {metrics['eval_1_2_gap']}단계 괴리)")
        if metrics["kpi_vs_1st_gap"] >= 2:
            reasons.append(
                f"정량 KPI({metrics['kpi_grade']}) ↔ 1차 평가({emp['eval_1st']['suggested_grade']}) 2단계 이상 괴리"
            )
        if judgment.get("bias_or_conflict_flag"):
            reasons.append(f"AI 편향/모순 감지: {judgment.get('bias_or_conflict_detail', '확인 필요')}")

    # 기준 3: 데이터 결측(피어리뷰 3건 미만) 또는 AI 확신 부족
    if "data_or_ai_uncertainty" in rules:
        if metrics["peer_count"] < 3:
            reasons.append(f"필수 데이터 결측 — 피어리뷰 {metrics['peer_count']}건 (최소 3건 미만)")
        if not judgment.get("sure", True):
            reasons.append("AI 판정 확신 부족 (근거 모호/외부 변수)")

    # 기준 4: 특수 예외 대상(수습·휴직복귀·부서이동) 또는 직전 대비 2단계 이상 급변
    if "special_or_jump" in rules:
        if metrics["special_status"] != "정규":
            reasons.append(f"특수 예외 대상({metrics['special_status']}) — 기간·기준 보정 필요")
        prev_gap = abs(GRADE_TO_NUM[ai_grade] - GRADE_TO_NUM[metrics["prev_grade"]])
        if prev_gap >= 2:
            reasons.append(f"직전 등급({metrics['prev_grade']}) 대비 {prev_gap}단계 급변 (→ {ai_grade})")

    return reasons


# ──────────────────────────────────────────────
# LLM 호출 헬퍼 (단독 호출 가능 -> evaluate.py 재사용)
# ──────────────────────────────────────────────

def format_employee_prompt(emp: dict, metrics: dict, re_eval_context: list[str] | None = None) -> str:
    kpi_lines = "\n".join(
        f"  - {k['metric']}: 목표 {k['target']}{k['unit']} / 실적 {k['actual']}{k['unit']} (가중치 {int(k['weight']*100)}%)"
        for k in emp["kpi_items"]
    )
    peer_lines = "\n".join(f"  {i+1}. {p}" for i, p in enumerate(emp["peer_reviews"]))
    extra = ""
    if re_eval_context:
        ctx = "\n".join(f"  - [보완 {i+1}] {c}" for i, c in enumerate(re_eval_context))
        extra = f"\n\n[결정권자 보완 근거 (재판정 지시)]\n{ctx}\n위 보완 근거를 기준표와 함께 검토하여 등급과 리포트를 다시 판정하세요."

    return f"""[직원 기본 정보]
- 사번/이름: {emp['emp_id']} {emp['name']} ({emp['division']} > {emp['team']} / {emp['role']}, {emp['level']})
- 재직상태: {emp['special_status']} | 직전 반기 등급: {emp['prev_grade']}
- 근태/징계: 지각 {emp['attendance']['late_days']}회, 결근 {emp['attendance']['absent_days']}회, 필수교육 이수={emp['attendance']['training_completed']}, 징계={emp['attendance']['disciplinary_action']}

[정량 KPI (코드 계산 결과: 가중 달성률 {metrics['kpi_score']}%, 정량 기준선 {metrics['kpi_grade']}등급)]
{kpi_lines}

[정성 MBO/OKR 추진 요약]
{emp['okr_summary']}

[주요 업적 및 업무 기록]
{emp['work_log']}

[동료 피어리뷰 ({len(emp['peer_reviews'])}건)]
{peer_lines}

[1차 평가자 소견 ({emp['eval_1st']['evaluator']})]
- 제안 등급: {emp['eval_1st']['suggested_grade']}
- 코멘트: {emp['eval_1st']['comment']}

[2차 평가자 소견 ({emp['eval_2nd']['evaluator']})]
- 제안 등급: {emp['eval_2nd']['suggested_grade']}
- 코멘트: {emp['eval_2nd']['comment']}{extra}
"""


def invoke_eval_llm(
    emp: dict,
    metrics: dict,
    re_eval_context: list[str] | None = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> EvalJudgment:
    llm = get_llm(provider=provider, model=model).with_structured_output(EvalJudgment)
    prompt = format_employee_prompt(emp, metrics, re_eval_context)
    return llm.invoke([
        {"role": "system", "content": EVAL_POLICY},
        {"role": "user", "content": prompt},
    ])


def invoke_reason_validator(
    emp: dict,
    ai_grade: str,
    target_grade: Optional[str],
    action: str,
    reason: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> ReasonValidity:
    llm = get_llm(provider=provider, model=model).with_structured_output(ReasonValidity)
    system = """너는 기업 인사위원회의 공정성 감사관이다.
연봉 결정권자(대표자)가 AI 인사평가 결과를 수정하거나 재판정을 요청할 때 입력한 사유가 공정하고 타당한지 검증한다.
- 타당함(True): 데이터에 반영되지 않은 구체적 업무 기여, 시장/기업 외부 환경 변화, 프로젝트 난이도, 협업 태도·리더십의 구체적 사례, 휴직/수습 보정 등 합리적 근거가 담긴 경우.
- 부당함(False): '그냥', '느낌상', '마음에 안 듦', '회식 불참', '친분', '말이 안 통함', 의미 없는 글자 채우기 등 객관적 업무 근거가 없는 자의적 사유."""
    user = f"""대상 직원: {emp['name']} ({emp['team']} {emp['role']})
AI 판정 등급: {ai_grade}
요청 동작: {action} (목표 등급: {target_grade or '재판정 위임'})
결정권자 입력 사유: {reason}"""
    return llm.invoke([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])


# ──────────────────────────────────────────────
# HR 결과 & 불변 감사 로그 저장소 (SQLite)
# ──────────────────────────────────────────────

def init_hr_store():
    conn = sqlite3.connect(HR_STORE_DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS eval_runs (
            thread_id TEXT PRIMARY KEY,
            emp_id TEXT NOT NULL,
            emp_name TEXT NOT NULL,
            division TEXT NOT NULL,
            team TEXT NOT NULL,
            role TEXT NOT NULL,
            status TEXT NOT NULL,
            ai_grade TEXT,
            final_grade TEXT,
            kpi_score REAL,
            reasons_json TEXT,
            re_eval_count INTEGER DEFAULT 0,
            llm_calls INTEGER DEFAULT 0,
            provider TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id TEXT NOT NULL,
            emp_id TEXT NOT NULL,
            emp_name TEXT NOT NULL,
            event_type TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            actor_name TEXT NOT NULL,
            ai_grade TEXT,
            final_grade TEXT,
            reason TEXT,
            detail TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def upsert_eval_run(
    thread_id: str,
    emp: dict,
    status: str,
    ai_grade: str = "",
    final_grade: str = "",
    kpi_score: float = 0.0,
    reasons: list[str] | None = None,
    re_eval_count: int = 0,
    llm_calls: int = 0,
    provider: str = "",
):
    now = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(HR_STORE_DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT created_at FROM eval_runs WHERE thread_id = ?", (thread_id,))
    row = cur.fetchone()
    created_at = row[0] if row else now
    cur.execute(
        """
        INSERT OR REPLACE INTO eval_runs
        (thread_id, emp_id, emp_name, division, team, role, status, ai_grade, final_grade,
         kpi_score, reasons_json, re_eval_count, llm_calls, provider, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            thread_id, emp["emp_id"], emp["name"], emp["division"], emp["team"], emp["role"],
            status, ai_grade, final_grade, kpi_score,
            json.dumps(reasons or [], ensure_ascii=False),
            re_eval_count, llm_calls, provider, created_at, now,
        ),
    )
    conn.commit()
    conn.close()


def append_audit_log(
    thread_id: str,
    emp: dict,
    event_type: str,
    actor_role: str,
    actor_name: str,
    ai_grade: str,
    final_grade: str,
    reason: str = "",
    detail: str = "",
):
    now = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(HR_STORE_DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO audit_logs
        (thread_id, emp_id, emp_name, event_type, actor_role, actor_name,
         ai_grade, final_grade, reason, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            thread_id, emp["emp_id"], emp["name"], event_type,
            actor_role, actor_name, ai_grade, final_grade, reason, detail, now,
        ),
    )
    conn.commit()
    conn.close()


init_hr_store()


# ──────────────────────────────────────────────
# LangGraph State & Graph 정의
# ──────────────────────────────────────────────

class EvalState(TypedDict, total=False):
    thread_id: str
    provider: str
    emp: dict
    metrics: dict
    judgment: dict
    reasons: list[str]
    force_review: bool             # 재판정 후에는 반드시 사람이 최종 확인
    re_eval_count: int
    re_eval_context: list[str]
    llm_calls: int
    human_response: dict           # review 노드에서 받은 결정권자 응답
    validation_error: str          # 수정 사유·권한 검증 실패 시 안내 메시지
    validation_status: str         # approved | re_evaluate | reject | invalid
    final_grade: str
    final_status: str              # auto_finalized | human_approved | human_modified | committee_hold


def node_calc_metrics(state: EvalState) -> dict:
    metrics = compute_quantitative_metrics(state["emp"])
    return {
        "metrics": metrics,
        "re_eval_count": state.get("re_eval_count", 0),
        "re_eval_context": state.get("re_eval_context", []),
        "llm_calls": state.get("llm_calls", 0),
        "force_review": state.get("force_review", False),
        "validation_error": "",
    }


def node_evaluate_llm(state: EvalState) -> dict:
    provider = state.get("provider") or os.getenv("LLM_PROVIDER", "anthropic")
    j = invoke_eval_llm(
        emp=state["emp"],
        metrics=state["metrics"],
        re_eval_context=state.get("re_eval_context") or None,
        provider=provider,
    )
    return {
        "judgment": j.model_dump(),
        "llm_calls": state.get("llm_calls", 0) + 1,
        "validation_error": "",
    }


def node_gate(state: EvalState) -> dict:
    reasons = stop_reasons(state["emp"], state["metrics"], state["judgment"])
    if state.get("force_review") and not reasons:
        reasons = ["재판정 완료 건 — 결정권자 최종 확인 필수"]
    return {"reasons": reasons}


def route_after_gate(state: EvalState) -> Literal["review", "finalize_auto"]:
    if state.get("reasons") or state.get("force_review"):
        return "review"
    return "finalize_auto"


def node_review(state: EvalState) -> dict:
    """
    사람 확인 노드 — 오직 interrupt()만 호출한다.
    LLM 호출이나 외부 시스템 반영은 절대 이 노드 안에 두지 않는다.
    """
    emp = state["emp"]
    metrics = state["metrics"]
    j = state["judgment"]
    re_cnt = state.get("re_eval_count", 0)

    payload = {
        "thread_id": state.get("thread_id", ""),
        "emp_id": emp["emp_id"],
        "emp_name": emp["name"],
        "org_info": f"{emp['division']} > {emp['team']} ({emp['role']}, {emp['level']})",
        "input_summary": {
            "special_status": emp["special_status"],
            "prev_grade": emp["prev_grade"],
            "kpi_score": metrics["kpi_score"],
            "kpi_grade": metrics["kpi_grade"],
            "kpi_items": emp["kpi_items"],
            "okr_summary": emp["okr_summary"],
            "work_log": emp["work_log"],
            "peer_reviews": emp["peer_reviews"],
            "eval_1st": emp["eval_1st"],
            "eval_2nd": emp["eval_2nd"],
            "attendance": emp["attendance"],
        },
        "ai_result": j,
        "stop_reasons": state.get("reasons", []),
        "impact_if_approved": (
            f"HR 인사·급여 시스템에 {emp['name']}님의 반기 최종 등급 [{j['grade']}]가 "
            f"확정 반영되고 본인에게 평가 결과가 통보됩니다. (확정 후 되돌릴 수 없음)"
        ),
        "re_eval_count": re_cnt,
        "max_re_eval": MAX_RE_EVAL,
        "re_eval_context": state.get("re_eval_context", []),
        "validation_error": state.get("validation_error", ""),
    }

    answer = interrupt(payload)
    return {"human_response": answer}


def node_validate_decision(state: EvalState) -> dict:
    """
    결정권자 응답 검증 노드 (review 바깥에 분리 — 사유 타당성 LLM 검증 안전 실행).
    - 일반 1·2차 평가자 차단
    - ±1단계 수정: 30자 이상 + 타당성 검증 → 통과 시 바로 반영
    - ±2단계 이상 수정: 직접 반영 차단 → '다시 판정' 안내
    - 다시 판정(re_evaluate): 횟수 상한(2회) 초과 시 인사위 보류, 30자 이상 + 타당성 검증 통과 시 재판정 회송
    """
    resp = state.get("human_response") or {}
    action = resp.get("action", "")
    actor_role = resp.get("actor_role", "ceo_or_comp_approver")
    actor_name = resp.get("actor_name", "대표이사(연봉결정권자)")
    target_grade = resp.get("target_grade")
    reason = (resp.get("reason") or "").strip()

    emp = state["emp"]
    ai_grade = state["judgment"]["grade"]
    re_cnt = state.get("re_eval_count", 0)
    provider = state.get("provider") or os.getenv("LLM_PROVIDER", "anthropic")

    # 1. 권한 체크: 일반 1·2차 평가자는 최종 승인·수정 불가
    if actor_role != "ceo_or_comp_approver":
        return {
            "validation_status": "invalid",
            "validation_error": "권한 오류: 일반 1·2차 평가자는 최종 등급 승인·수정을 할 수 없습니다. 대표자 또는 연봉 결정권자 권한으로 전환하세요.",
        }

    # 2. 원안 승인
    if action == "approve":
        return {
            "validation_status": "approved",
            "final_grade": ai_grade,
            "final_status": "human_approved",
            "validation_error": "",
        }

    # 3. 반려 / 인사위원회 보류
    if action == "reject":
        return {
            "validation_status": "reject",
            "final_grade": "",
            "final_status": "committee_hold",
            "validation_error": "",
        }

    # 4. ±1단계 수정 후 즉시 승인
    if action == "modify_approve":
        if target_grade not in GRADE_TO_NUM:
            return {
                "validation_status": "invalid",
                "validation_error": "수정할 목표 등급(S/A/B/C/D)을 선택해 주세요.",
            }
        diff = abs(GRADE_TO_NUM[target_grade] - GRADE_TO_NUM[ai_grade])
        if diff == 0:
            return {
                "validation_status": "approved",
                "final_grade": ai_grade,
                "final_status": "human_approved",
                "validation_error": "",
            }
        if diff >= 2:
            return {
                "validation_status": "invalid",
                "validation_error": (
                    f"공정성 가드레일 차단: AI 기준 등급({ai_grade}) 대비 {diff}단계 차이({target_grade})는 "
                    f"직접 수정할 수 없습니다(최대 ±1단계). 타당한 근거를 30자 이상 입력해 '다시 판정'을 요청하세요."
                ),
            }
        if len(reason) < MIN_REASON_LENGTH:
            return {
                "validation_status": "invalid",
                "validation_error": (
                    f"수정 사유 길이 미달: 현재 {len(reason)}자입니다. "
                    f"공정한 감사 기록을 위해 최소 {MIN_REASON_LENGTH}자 이상(잡플래닛 리뷰 기준) 구체적으로 작성해 주세요."
                ),
            }
        # LLM 사유 타당성 검증
        validity = invoke_reason_validator(
            emp=emp, ai_grade=ai_grade, target_grade=target_grade,
            action="±1단계 수정 승인", reason=reason, provider=provider,
        )
        if not validity.is_valid:
            append_audit_log(
                thread_id=state["thread_id"], emp=emp, event_type="modify_rejected_by_guardrail",
                actor_role=actor_role, actor_name=actor_name,
                ai_grade=ai_grade, final_grade=target_grade,
                reason=reason, detail=f"타당성 검증 반려: {validity.feedback}",
            )
            return {
                "validation_status": "invalid",
                "validation_error": f"수정 사유 타당성 검증 반려: {validity.feedback}",
            }
        return {
            "validation_status": "approved",
            "final_grade": target_grade,
            "final_status": "human_modified",
            "validation_error": "",
        }

    # 5. 다시 판정 (re_evaluate — 2단계 이상 조정 포함, 최대 2회 상한)
    if action == "re_evaluate":
        if re_cnt >= MAX_RE_EVAL:
            return {
                "validation_status": "reject",
                "final_grade": "",
                "final_status": "committee_hold",
                "validation_error": f"재판정 상한({MAX_RE_EVAL}회)을 초과하여 인사위원회 보류 이관 처리되었습니다.",
            }
        if len(reason) < MIN_REASON_LENGTH:
            return {
                "validation_status": "invalid",
                "validation_error": (
                    f"재판정 보완 근거 길이 미달: 현재 {len(reason)}자입니다. "
                    f"최소 {MIN_REASON_LENGTH}자 이상 구체적인 보완 맥락(외부 상황, 협업 기여 등)을 입력해 주세요."
                ),
            }
        validity = invoke_reason_validator(
            emp=emp, ai_grade=ai_grade, target_grade=target_grade,
            action="보완 근거 기반 다시 판정", reason=reason, provider=provider,
        )
        if not validity.is_valid:
            append_audit_log(
                thread_id=state["thread_id"], emp=emp, event_type="re_eval_rejected_by_guardrail",
                actor_role=actor_role, actor_name=actor_name,
                ai_grade=ai_grade, final_grade=target_grade or "",
                reason=reason, detail=f"재판정 근거 타당성 반려: {validity.feedback}",
            )
            return {
                "validation_status": "invalid",
                "validation_error": f"보완 근거 타당성 검증 반려: {validity.feedback}",
            }
        new_ctx = list(state.get("re_eval_context", []))
        hint = f"[희망 참고 등급: {target_grade}] " if target_grade else ""
        new_ctx.append(f"{hint}{reason} (제출자: {actor_name})")
        append_audit_log(
            thread_id=state["thread_id"], emp=emp, event_type="re_evaluate_requested",
            actor_role=actor_role, actor_name=actor_name,
            ai_grade=ai_grade, final_grade="",
            reason=reason, detail=f"{re_cnt + 1}차 재판정 요청 승인 → LLM 재평가 회송",
        )
        return {
            "validation_status": "re_evaluate",
            "re_eval_count": re_cnt + 1,
            "re_eval_context": new_ctx,
            "force_review": True,
            "validation_error": "",
        }

    return {
        "validation_status": "invalid",
        "validation_error": f"알 수 없는 응답 동작입니다: {action}",
    }


def route_after_validate(state: EvalState) -> Literal["finalize_approved", "evaluate_llm", "hold_committee", "review"]:
    status = state.get("validation_status", "invalid")
    if status == "approved":
        return "finalize_approved"
    if status == "re_evaluate":
        return "evaluate_llm"
    if status == "reject":
        return "hold_committee"
    return "review"


def node_finalize_auto(state: EvalState) -> dict:
    """외부 반영(자동 확정): 위험 기준에 걸리지 않은 정상 건을 HR 시스템에 자동 확정 반영한다."""
    emp = state["emp"]
    j = state["judgment"]
    grade = j["grade"]
    upsert_eval_run(
        thread_id=state["thread_id"], emp=emp, status="auto_finalized",
        ai_grade=grade, final_grade=grade, kpi_score=state["metrics"]["kpi_score"],
        reasons=[], re_eval_count=state.get("re_eval_count", 0),
        llm_calls=state.get("llm_calls", 1), provider=state.get("provider", ""),
    )
    append_audit_log(
        thread_id=state["thread_id"], emp=emp, event_type="auto_finalized",
        actor_role="system_auto", actor_name="HR-HITL 자동화 엔진",
        ai_grade=grade, final_grade=grade,
        reason="멈춤 기준 미해당(정상 범위·근거 일치·결측 없음)",
        detail="HR 급여·인사 시스템 자동 확정 반영 완료",
    )
    return {"final_grade": grade, "final_status": "auto_finalized"}


def node_finalize_approved(state: EvalState) -> dict:
    """외부 반영(사람 승인/±1단계 수정 확정): 결정권자의 최종 승인을 거쳐 HR 시스템에 반영한다."""
    emp = state["emp"]
    ai_grade = state["judgment"]["grade"]
    final_grade = state.get("final_grade") or ai_grade
    final_status = state.get("final_status", "human_approved")
    resp = state.get("human_response") or {}
    actor_role = resp.get("actor_role", "ceo_or_comp_approver")
    actor_name = resp.get("actor_name", "대표이사(연봉결정권자)")
    reason = (resp.get("reason") or "").strip() or "AI 평가 원안 및 근거 확인 후 승인"

    upsert_eval_run(
        thread_id=state["thread_id"], emp=emp, status=final_status,
        ai_grade=ai_grade, final_grade=final_grade, kpi_score=state["metrics"]["kpi_score"],
        reasons=state.get("reasons", []), re_eval_count=state.get("re_eval_count", 0),
        llm_calls=state.get("llm_calls", 1), provider=state.get("provider", ""),
    )
    append_audit_log(
        thread_id=state["thread_id"], emp=emp, event_type=final_status,
        actor_role=actor_role, actor_name=actor_name,
        ai_grade=ai_grade, final_grade=final_grade,
        reason=reason,
        detail=f"HR 급여·인사 시스템 최종 확정 반영 완료 (AI 원안 {ai_grade} → 확정 {final_grade})",
    )
    return {"final_grade": final_grade, "final_status": final_status}


def node_hold_committee(state: EvalState) -> dict:
    """반려 / 인사위원회 보류 이관: HR 시스템에 반영하지 않고 보류한다."""
    emp = state["emp"]
    ai_grade = state["judgment"]["grade"]
    resp = state.get("human_response") or {}
    actor_role = resp.get("actor_role", "ceo_or_comp_approver")
    actor_name = resp.get("actor_name", "대표이사(연봉결정권자)")
    reason = (resp.get("reason") or "").strip() or state.get("validation_error") or "결정권자 반려 — 인사위원회 심의 이관"

    upsert_eval_run(
        thread_id=state["thread_id"], emp=emp, status="committee_hold",
        ai_grade=ai_grade, final_grade="보류(인사위)", kpi_score=state["metrics"]["kpi_score"],
        reasons=state.get("reasons", []), re_eval_count=state.get("re_eval_count", 0),
        llm_calls=state.get("llm_calls", 1), provider=state.get("provider", ""),
    )
    append_audit_log(
        thread_id=state["thread_id"], emp=emp, event_type="committee_hold",
        actor_role=actor_role, actor_name=actor_name,
        ai_grade=ai_grade, final_grade="보류(인사위)",
        reason=reason,
        detail="외부 HR 시스템 반영 없음(0건) — 인사위원회 심의 보류",
    )
    return {"final_grade": "보류(인사위)", "final_status": "committee_hold"}


# ──────────────────────────────────────────────
# 컴파일된 앱(싱글턴 SqliteSaver) & 서비스 API 헬퍼
# ──────────────────────────────────────────────

_SQLITE_CONN: Optional[sqlite3.Connection] = None
_COMPILED_APP = None


def get_compiled_app():
    global _SQLITE_CONN, _COMPILED_APP
    if _COMPILED_APP is not None:
        return _COMPILED_APP

    _SQLITE_CONN = sqlite3.connect(str(CHECKPOINT_DB_PATH), check_same_thread=False)
    checkpointer = SqliteSaver(_SQLITE_CONN)

    g = StateGraph(EvalState)
    g.add_node("calc_metrics", node_calc_metrics)
    g.add_node("evaluate_llm", node_evaluate_llm)
    g.add_node("gate", node_gate)
    g.add_node("review", node_review)
    g.add_node("validate_decision", node_validate_decision)
    g.add_node("finalize_auto", node_finalize_auto)
    g.add_node("finalize_approved", node_finalize_approved)
    g.add_node("hold_committee", node_hold_committee)

    g.add_edge(START, "calc_metrics")
    g.add_edge("calc_metrics", "evaluate_llm")
    g.add_edge("evaluate_llm", "gate")
    g.add_conditional_edges("gate", route_after_gate, ["review", "finalize_auto"])
    g.add_edge("review", "validate_decision")
    g.add_conditional_edges(
        "validate_decision",
        route_after_validate,
        ["finalize_approved", "evaluate_llm", "hold_committee", "review"],
    )
    g.add_edge("finalize_auto", END)
    g.add_edge("finalize_approved", END)
    g.add_edge("hold_committee", END)

    _COMPILED_APP = g.compile(checkpointer=checkpointer)
    return _COMPILED_APP


def start_evaluation(emp: dict, provider: Optional[str] = None) -> dict:
    """직원 1명에 대한 인사평가 워크플로를 시작한다."""
    app = get_compiled_app()
    selected_provider = provider or os.getenv("LLM_PROVIDER", "anthropic")
    thread_id = f"{emp['emp_id']}-{uuid.uuid4().hex[:6]}"
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
    }

    result = app.invoke(
        {
            "thread_id": thread_id,
            "provider": selected_provider,
            "emp": emp,
        },
        config,
    )

    snap = app.get_state(config)
    if snap.next:
        # interrupt로 승인 대기 상태
        vals = snap.values
        upsert_eval_run(
            thread_id=thread_id,
            emp=emp,
            status="pending_review",
            ai_grade=vals["judgment"]["grade"],
            final_grade="",
            kpi_score=vals["metrics"]["kpi_score"],
            reasons=vals.get("reasons", []),
            re_eval_count=vals.get("re_eval_count", 0),
            llm_calls=vals.get("llm_calls", 1),
            provider=selected_provider,
        )
        return {
            "thread_id": thread_id,
            "status": "pending_review",
            "next": list(snap.next),
            "interrupt_payload": result["__interrupt__"][0].value if "__interrupt__" in result else None,
        }
    else:
        return {
            "thread_id": thread_id,
            "status": result.get("final_status", "auto_finalized"),
            "next": [],
            "final_grade": result.get("final_grade"),
        }


def resume_evaluation(thread_id: str, decision_payload: dict) -> dict:
    """승인 대기 중인 thread_id를 결정권자 응답으로 이어서 실행한다."""
    app = get_compiled_app()
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
    }
    result = app.invoke(Command(resume=decision_payload), config)
    snap = app.get_state(config)
    vals = snap.values

    if snap.next:
        # 검증 실패로 반려되거나 재판정 후 다시 승인 대기
        upsert_eval_run(
            thread_id=thread_id,
            emp=vals["emp"],
            status="pending_review",
            ai_grade=vals["judgment"]["grade"],
            final_grade="",
            kpi_score=vals["metrics"]["kpi_score"],
            reasons=vals.get("reasons", []),
            re_eval_count=vals.get("re_eval_count", 0),
            llm_calls=vals.get("llm_calls", 1),
            provider=vals.get("provider", ""),
        )
        return {
            "thread_id": thread_id,
            "status": "pending_review",
            "next": list(snap.next),
            "validation_error": vals.get("validation_error", ""),
            "re_eval_count": vals.get("re_eval_count", 0),
            "interrupt_payload": result["__interrupt__"][0].value if "__interrupt__" in result else None,
        }
    else:
        return {
            "thread_id": thread_id,
            "status": result.get("final_status", "human_approved"),
            "next": [],
            "final_grade": result.get("final_grade"),
            "validation_error": "",
        }


def get_thread_detail(thread_id: str) -> Optional[dict]:
    """체크포인터(SqliteSaver)에서 특정 thread_id의 현재 스냅샷을 읽어온다."""
    app = get_compiled_app()
    config = {"configurable": {"thread_id": thread_id}}
    snap = app.get_state(config)
    if not snap or not snap.values:
        return None
    vals = snap.values
    interrupt_val = None
    if snap.tasks and snap.tasks[0].interrupts:
        interrupt_val = snap.tasks[0].interrupts[0].value
    return {
        "thread_id": thread_id,
        "next": list(snap.next),
        "is_pending": bool(snap.next),
        "emp": vals.get("emp"),
        "metrics": vals.get("metrics"),
        "judgment": vals.get("judgment"),
        "reasons": vals.get("reasons", []),
        "re_eval_count": vals.get("re_eval_count", 0),
        "max_re_eval": MAX_RE_EVAL,
        "re_eval_context": vals.get("re_eval_context", []),
        "llm_calls": vals.get("llm_calls", 0),
        "validation_error": vals.get("validation_error", ""),
        "final_grade": vals.get("final_grade", ""),
        "final_status": vals.get("final_status", "pending_review" if snap.next else "completed"),
        "interrupt_payload": interrupt_val,
    }
