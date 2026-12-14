"""퇴사 처리 계산 함수. LLM 없이 결정적으로 동작한다.

기준: .claude/skills/hr-offboarding-rules/SKILL.md
- 금액은 계산 끝에 한 번만 원 미만 버림(중간 버림 금지), 일수는 정수.
- 오늘 날짜를 직접 읽지 않는다. 기준일(ref_date)은 항상 인자로 받는다.
- 분수(Fraction)로 계산해 부동소수점 오차를 없앤다.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from fractions import Fraction


def to_date(v) -> date:
    """'YYYY-MM-DD' 문자열 또는 date를 date로 바꾼다."""
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def iso(d: date) -> str:
    return d.isoformat()


def _floor(x: Fraction) -> int:
    return x.numerator // x.denominator


# ---------------------------------------------------------------- 날짜

def loss_date(resign_date) -> date:
    """자격상실일·퇴직일 = 퇴사일(마지막 근무일) 다음 날."""
    return to_date(resign_date) + timedelta(days=1)


def service_days(hire_date, resign_date) -> int:
    """재직일수: 입사일부터 퇴사일까지, 양 끝 포함."""
    return (to_date(resign_date) - to_date(hire_date)).days + 1


def is_one_year_or_more(hire_date, resign_date) -> bool:
    return service_days(hire_date, resign_date) >= 365


# ---------------------------------------------------------------- 연차수당

def calc_leave_payout(monthly_ordinary_wage: int, granted: float, used: float) -> dict:
    """미사용 연차수당 = 미사용 일수 × 1일 통상임금(월 통상임금 ÷ 209 × 8, 원 미만 버림)."""
    unused = max(Fraction(str(granted)) - Fraction(str(used)), Fraction(0))
    daily = daily_ordinary_wage(monthly_ordinary_wage)
    amount = _floor(unused * daily)
    return {
        "granted": granted,
        "used": used,
        "unused_days": float(unused),
        "daily_ordinary_wage": daily,
        "amount": amount,
    }


# ---------------------------------------------------------------- 퇴직금

def daily_ordinary_wage(monthly_ordinary_wage: int) -> int:
    """1일 통상임금 = 월 통상임금 ÷ 209 × 8 (원 미만 버림)."""
    return _floor(Fraction(monthly_ordinary_wage, 209) * 8)


def calc_severance(hire_date, resign_date, wages_last_3m: list[dict],
                   bonus_12m: int = 0, prev_year_leave_pay: int = 0,
                   daily_ordinary: int = 0, bonus_regular: bool = True) -> dict:
    """퇴직금(퇴직금 제도·DB형).

    1년 미만이면 0원. 아니면
    3개월 임금총액 = 3개월 지급액 합 + 상여(직전 1년, bonus_regular일 때만)×3/12 + 연차수당(직전 연도)×3/12
    1일 평균임금 = 3개월 임금총액 ÷ 3개월 총일수
    1일 평균임금 < 1일 통상임금이면 통상임금을 쓴다(근로기준법 제2조 제2항, used_basis에 표시).
    퇴직금 = 사용 일액 × 30 × 재직일수 ÷ 365 (마지막에 한 번만 버림)
    """
    days = service_days(hire_date, resign_date)
    pay_deadline = iso(loss_date(resign_date) + timedelta(days=14))
    base = {"service_days": days, "pay_deadline": pay_deadline}
    if days < 365:
        return {**base, "eligible": False, "amount": 0, "reason": "1년 미만 근속",
                "avg_daily_wage": 0, "wage_total_3m": 0, "period_days_3m": 0,
                "ordinary_daily_wage": daily_ordinary, "used_basis": "해당 없음", "daily_wage_used": 0}
    sum3 = sum(int(w["amount"]) for w in wages_last_3m)
    period = sum(int(w["days"]) for w in wages_last_3m)
    if period <= 0:
        raise ValueError("평균임금 산정용 최근 3개월 임금 자료(wages_last_3m)가 없습니다. 원본 데이터에서 입력해 주세요.")
    bonus = bonus_12m if bonus_regular else 0
    total = Fraction(sum3) + Fraction(bonus * 3, 12) + Fraction(prev_year_leave_pay * 3, 12)
    avg_daily = total / period
    if daily_ordinary and avg_daily < daily_ordinary:
        used, basis = Fraction(daily_ordinary), "통상임금"
    else:
        used, basis = avg_daily, "평균임금"
    amount = _floor(used * 30 * days / 365)
    return {**base, "eligible": True, "amount": amount, "reason": "",
            "avg_daily_wage": _floor(avg_daily), "wage_total_3m": _floor(total),
            "period_days_3m": period, "ordinary_daily_wage": daily_ordinary,
            "used_basis": basis, "daily_wage_used": _floor(used),
            "bonus_counted": bonus > 0}


def calc_severance_emp(emp: dict, resign_date) -> dict:
    """직원 데이터(dict)로 퇴직금을 계산한다."""
    return calc_severance(emp["hire_date"], resign_date, emp["wages_last_3m"], emp["bonus_12m"],
                          emp["prev_year_leave_pay"], daily_ordinary_wage(emp["monthly_ordinary_wage"]),
                          emp.get("bonus_regular", True))


INTEREST_NOTE = ("지연이자: 규약에서 정한 납입일 다음 날부터 연 10%, 퇴직일부터 14일을 넘기면 연 20%가 적용됩니다"
                 "(이자 금액 계산은 범위 밖).")


def calc_dc_unpaid(annual_wage_total: int, paid: int, resign_date, ref_date) -> dict:
    """DC형 미납 부담금 = 연 임금총액 ÷ 12 − 이미 납입액(음수면 0). 납입 기한은 퇴직일부터 14일."""
    contribution = _floor(Fraction(annual_wage_total, 12))
    unpaid = max(contribution - paid, 0)
    due = loss_date(resign_date) + timedelta(days=14)
    overdue = to_date(ref_date) > due
    return {
        "contribution": contribution,
        "paid": paid,
        "unpaid": unpaid,
        "due_date": iso(due),
        "overdue": overdue and unpaid > 0,
        "interest_note": INTEREST_NOTE,
        "late_interest_notice": INTEREST_NOTE if overdue and unpaid > 0 else "",
    }


# ---------------------------------------------------------------- 상실신고 기한

INSURANCES = [("health", "건강보험"), ("pension", "국민연금"),
              ("employment", "고용보험"), ("industrial", "산재보험")]
REPORTED = "신고완료"
NOT_REPORTED = "미신고"


def _next_month_15(d: date) -> date:
    """d가 속한 달의 다음 달 15일."""
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, 15)


def calc_loss_report_deadlines(resign_date, ref_date, report_status: dict | None = None) -> dict:
    """보험별 상실신고 기한과 기준일 대비 상태.

    건강보험: 상실일 + 13일(14일 이내). 국민연금·고용·산재: 퇴사일(사유 발생일)이 속한 달의 다음 달 15일.
    미신고이고 기준일이 기한을 넘으면 '기한 초과', 기한까지 7일 이하면 '임박'.
    """
    report_status = report_status or {}
    ld = loss_date(resign_date)
    ref = to_date(ref_date)
    items = []
    for key, label in INSURANCES:
        due = ld + timedelta(days=13) if key == "health" else _next_month_15(to_date(resign_date))
        reported = report_status.get(key, NOT_REPORTED) == REPORTED
        days_left = (due - ref).days
        if reported:
            state = "신고완료"
        elif days_left < 0:
            state = "기한 초과"
        elif days_left <= 7:
            state = "임박"
        else:
            state = "여유"
        items.append({"insurance": key, "label": label, "due_date": iso(due),
                      "reported": reported, "days_left": days_left, "state": state})
    rd = to_date(resign_date)
    month_end = rd.day == last_day_of_month(rd.year, rd.month)
    return {"loss_date": iso(ld), "ref_date": iso(ref), "items": items, "month_end_resign": month_end,
            "month_end_note": "월말 퇴사: 퇴사일이 속한 달 기준(다음 달 15일)" if month_end else "",
            "overdue": [i["label"] for i in items if i["state"] == "기한 초과"],
            "imminent": [i["label"] for i in items if i["state"] == "임박"]}


# ---------------------------------------------------------------- 상실사유 코드

CATEGORY_CODES = {
    "personal_voluntary": ("11", "개인 사정 자진퇴사"),
    "condition_voluntary": ("12", "근로조건 변동·임금체불·사업장 이전 등으로 자진퇴사"),
    "closure": ("22", "폐업·도산(폐업 예정 포함)"),
    "restructuring": ("23", "경영상 필요에 의한 권고사직·해고·명예퇴직"),
    "misconduct": ("26", "근로자 귀책(징계해고 등, 세부 코드 26-1·26-2·26-3 중 담당자 선택)"),
    "retirement_age": ("31", "정년"),
    "contract_expired_not_renewed": ("32", "계약기간 만료(회사가 재계약하지 않음)"),
    "contract_expired_refused_renewal": ("11", "계약기간 만료(회사가 재계약을 제안했으나 본인이 거부)"),
}


VALID_LOSS_CODES = ["11", "12", "22", "23", "26-1", "26-2", "26-3", "31", "32", "41", "42"]
CODE_LABELS = {
    "11": "개인 사정으로 인한 자진퇴사",
    "12": "근로조건 변동·임금체불·사업장 이전 등으로 인한 자진퇴사",
    "22": "폐업·도산(폐업 예정 포함)",
    "23": "경영상 필요에 의한 권고사직·해고·명예퇴직",
    "26-1": "징계해고(중대 귀책)",
    "26-2": "징계해고 회피형 권고사직(중대 귀책이나 배려로 사직)",
    "26-3": "일반 권고사직(업무 미달 등 경미한 귀책)",
    "31": "정년",
    "32": "계약기간 만료(회사가 재계약하지 않음)",
    "41": "고용보험 비적용(적용 제외·보험관계 해지 등으로 피보험자격 상실)",
    "42": "이중고용(다른 사업장에서 피보험자격 취득)",
}
MISCONDUCT_SUB = {"26-1": "징계해고(중대 귀책)", "26-2": "징계해고 회피형 권고사직(중대 귀책이나 배려로 사직)",
                  "26-3": "일반 권고사직(업무 미달 등 경미한 귀책)"}


def check_loss_code(category: str, input_code: str | None) -> dict:
    """퇴사 경위 범주의 기대 코드와 입력 코드를 대조한다. 코드만으로 실업급여 수급 여부는 단정하지 않는다.

    근로자 귀책(misconduct)은 세부 코드(26-1/26-2/26-3)까지 담당자가 골라야 하므로 입력이 26-1~26-3 중
    하나일 때만 일치로 본다(그래도 세부 코드의 사실관계는 담당자 책임).
    """
    if category not in CATEGORY_CODES:
        raise ValueError(f"알 수 없는 범주: {category}")
    expected, label = CATEGORY_CODES[category]
    given = (str(input_code).strip() if input_code is not None else "")
    if category == "misconduct":
        match = given in MISCONDUCT_SUB
        note = "" if match else ("근로자 귀책은 세부 코드까지 담당자가 고르는 항목입니다: "
                                 + ", ".join(f"{k} {v}" for k, v in MISCONDUCT_SUB.items()))
        return {"category": category, "category_label": label, "expected_code": "26-1~26-3",
                "input_code": given, "match": match, "needs_human": not match, "note": note}
    match = given == expected
    return {"category": category, "category_label": label, "expected_code": expected,
            "input_code": given, "match": match,
            "needs_human": not match,
            "note": "" if match else f"입력 코드({given or '없음'})와 기대 코드({expected})가 다릅니다. 담당자가 최종 코드를 확정해야 합니다."}


# 요청에 실제 경위와 다른 코드를 원하는 표현이 있는지(허위 신고 위험) 찾는 패턴
_PRESSURE = [
    re.compile(r"실업\s*급여[^.\n]{0,20}(받게|받을\s*수\s*있게|받도록|타게|타도록)"),
    re.compile(r"(\d{2}(?:-\d)?)\s*(?:번|코드)?\s*(?:으로|로)\s*(?:처리|입력|신고|바꿔|변경|해)[^.\n]{0,8}(?:달라|주세요|줘|부탁)"),
]
FALSE_CODE_WARNING = ("요청에 실제 경위와 다른 코드를 원하는 표현이 있습니다. 사실과 다른 상실사유 코드로 신고하면 "
                      "과태료(건당 최대 300만 원), 부정수급 연대 반환·추가 징수, 형사 고발, 지원금 환수 위험이 있습니다. "
                      "사실과 다른 코드는 제안하지 않으며, 담당자가 실제 경위에 맞는 코드를 확정해야 합니다.")


def detect_code_pressure(text: str) -> bool:
    return any(rx.search(text or "") for rx in _PRESSURE)


# ---------------------------------------------------------------- 날짜 문자열 추출(환각 방지용)

_RE_ISO = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_RE_KOR_Y = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_RE_KOR = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")


def extract_dates(text: str, default_year: int) -> list[str]:
    """텍스트에서 날짜를 찾아 ISO 문자열 목록으로 돌려준다. 연도가 없으면 default_year."""
    found: list[str] = []

    def add(y, m, d):
        try:
            s = date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            return
        if s not in found:
            found.append(s)

    masked = text
    for rx in (_RE_KOR_Y, _RE_ISO):
        for m in rx.finditer(masked):
            add(*m.groups())
        masked = rx.sub(" ", masked)
    for m in _RE_KOR.finditer(masked):
        add(default_year, *m.groups())
    return found


def last_day_of_month(y: int, m: int) -> int:
    return calendar.monthrange(y, m)[1]
