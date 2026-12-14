"""「원본 데이터」 화면용 읽기 전용 기준표. 근거·확인 상태는 docs/legal-check.md(2026-12-14 대조) 기준이다."""
from __future__ import annotations

from .tools import calc, documents

OK = "원문 일치"
UNV = "원문 미확인"


def _code_status(code: str) -> str:
    if code in ("11",):
        return "원문(판결문 경유) 일치"
    if code.startswith("26"):
        return "26은 원문(판결문 경유) 일치, 세부 코드 26-1~26-3과 위험 안내는 노무법인 2차 자료(" + UNV + ")"
    if code in ("41", "42"):
        return "사용자 HR 실무 확인(2026-12-14), 법령 원문 " + UNV
    if code == "22":
        return "사용자 HR 실무 확정(2026-12-14), 원문 " + UNV
    return UNV


def build_rules() -> dict:
    cat_by_code = {}
    for cat, (code, label) in calc.CATEGORY_CODES.items():
        cat_by_code.setdefault(code if code != "26" else "26-1~26-3", []).append(label)
    loss_rows = []
    for code, label in calc.CODE_LABELS.items():
        loss_rows.append({"code": code, "label": label,
                          "category": " / ".join(cat_by_code.get(code, cat_by_code.get(code.split("-")[0], []))) or "-",
                          "risk": documents.CODE_RISK.get(code, "안내 자료 없음(" + UNV + ")"),
                          "status": _code_status(code)})
    cat_rows = [{"category": k, "category_label": label, "expected_code": code if code != "26" else "26-1~26-3 중 담당자 선택",
                 "status": "11·26 외 " + UNV + ", 재계약 거부 시 11은 " + UNV}
                for k, (code, label) in calc.CATEGORY_CODES.items()]
    return {"basis_note": "근거·확인 상태는 docs/legal-check.md(2026-12-14, 국가법령정보센터 조문·공단 안내 대조) 기준입니다. "
                          "'원문 미확인'은 원문에서 문장을 찾지 못해 업계 통용 기준으로 쓴 항목입니다.",
            "tables": [
                {"id": "loss_codes", "title": "고용보험 상실사유 코드", "columns": _cols(
                    code="코드", label="한글 뜻", category="퇴사 경위 범주", risk="회사 위험 안내", status="근거·확인 상태"),
                 "rows": loss_rows},
                {"id": "category_map", "title": "퇴사 경위 범주와 기대 코드 대조", "columns": _cols(
                    category="범주 키", category_label="퇴사 경위", expected_code="기대 코드", status="근거·확인 상태"),
                 "rows": cat_rows},
                {"id": "deadlines", "title": "4대보험 상실신고 기한", "columns": _cols(
                    item="보험", rule="기준", basis="근거", status="확인 상태"),
                 "rows": [
                     {"item": "자격상실일", "rule": "퇴사일(마지막 근무일) 다음 날",
                      "basis": "국민연금법 제12조 제1항, 고용보험법 제14조 제1항", "status": OK + "(산재 " + UNV + ")"},
                     {"item": "건강보험", "rule": "자격상실일부터 14일 이내(상실일 + 13일)",
                      "basis": "국민건강보험법 제9·10조(14일). +13일 환산은 해석", "status": "14일 " + OK + ", +13일 환산 " + UNV},
                     {"item": "국민연금", "rule": "퇴사일(사유 발생일)이 속한 달의 다음 달 15일",
                      "basis": "국민연금법 시행규칙 제6조 제1항. 월말 퇴사 처리는 사용자 HR 실무 확정(2026-12-14)", "status": OK},
                     {"item": "고용보험", "rule": "퇴사일(사유 발생일)이 속한 달의 다음 달 15일",
                      "basis": "고용보험법 시행령 제7조 제1항", "status": OK},
                     {"item": "산재보험", "rule": "고용보험과 같은 기준 적용(업계 통용)",
                      "basis": "근로자 개별 상실신고 기한 조문을 찾지 못함", "status": UNV},
                     {"item": "상태 표시", "rule": "미신고이고 기준일이 기한을 넘으면 기한 초과, 기한까지 7일 이하면 임박",
                      "basis": "서비스 규칙", "status": "서비스 규칙"}]},
                {"id": "formulas", "title": "계산 공식", "columns": _cols(
                    item="항목", rule="기준", basis="근거", status="확인 상태"),
                 "rows": [
                     {"item": "재직일수", "rule": "입사일부터 퇴사일까지 양 끝 포함, 1년 이상 근속은 365일 이상",
                      "basis": "근로자퇴직급여 보장법 제4조(1년 이상)", "status": OK},
                     {"item": "1일 통상임금", "rule": "월 통상임금 ÷ 209 × 8, 원 미만 버림",
                      "basis": "근로기준법 시행령 제6조(산식 구조). 209는 관행 값(고용노동부 상담 답변)", "status": "구조 " + OK + ", 209는 관행"},
                     {"item": "미사용 연차수당", "rule": "(부여 − 사용, 음수면 0) × 1일 통상임금",
                      "basis": "서비스 규칙(근로기준법 연차수당 기준)", "status": "서비스 규칙"},
                     {"item": "평균임금", "rule": "(최근 3개월 임금 + 직전 1년 상여×3/12 + 직전 연도 미사용 연차수당×3/12) ÷ 3개월 총일수",
                      "basis": "근로기준법 제2조 제1항 제6호, 고용노동부 질의회시(상여·연차 3/12)", "status": OK},
                     {"item": "상여 반영 조건", "rule": "지급조건이 명시되었거나 관례로 계속 지급된 상여(bonus_regular)만 반영",
                      "basis": "고용노동부 질의회시", "status": OK},
                     {"item": "통상임금 하한", "rule": "1일 평균임금이 1일 통상임금보다 적으면 통상임금 사용",
                      "basis": "근로기준법 제2조 제2항", "status": OK},
                     {"item": "퇴직금", "rule": "1일 사용 임금 × 30 × 재직일수 ÷ 365, 마지막에 한 번만 원 미만 버림, 1년 미만은 0원",
                      "basis": "근로자퇴직급여 보장법 제8조(1년당 30일분). ×재직일수/365 환산식 원문 없음", "status": "30일분 " + OK + ", 일할 환산식 " + UNV},
                     {"item": "퇴직금 지급 기한", "rule": "퇴직일(퇴사일 다음 날)부터 14일 이내",
                      "basis": "근로자퇴직급여 보장법 제9조 제1항", "status": OK + "(기산일 해석 " + UNV + ")"},
                     {"item": "DC 부담금", "rule": "연 임금총액 ÷ 12 − 납입액(음수면 0), 퇴직 후 14일 이내 납입",
                      "basis": "근로자퇴직급여 보장법 제20조", "status": OK},
                     {"item": "DC 지연이자", "rule": "정해진 납입일 다음 날부터 연 10%, 14일 초과 시 연 20%(금액 계산은 범위 밖)",
                      "basis": "근로자퇴직급여 보장법 시행령 제11조", "status": OK},
                     {"item": "범위 밖", "rule": "퇴직소득세, 회사별 취업규칙 특수 규정, 평균임금 제외 기간(수습·휴업·출산휴가 등)",
                      "basis": "서비스 범위", "status": "범위 밖"}]},
            ]}


def _cols(**kw) -> list[dict]:
    return [{"key": k, "label": v} for k, v in kw.items()]
