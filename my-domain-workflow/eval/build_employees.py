"""data/employees.json(가상 직원 12명)을 만든다. 실제 개인정보 없음, 금액 단위 원.

wages_last_3m은 직원마다 실제 퇴직일 기준 3개월(퇴직일 전날부터 거슬러 3개월)로 만든다.
대부분은 월 지급액을 통상임금의 1.3배(연장근로 등 포함)로 두어 평균임금 >= 통상임금이 되게 하고,
E004만 통상임금 월액과 같게 두어 통상임금 하한 적용을 시험한다.
"""
import calendar
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def minus_3_months(d: date) -> date:
    m = d.month - 3
    y = d.year
    if m < 1:
        m += 12
        y -= 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def wages_3m(resign: str, monthly_pay: int) -> list[dict]:
    r = date.fromisoformat(resign)
    cur = minus_3_months(r + timedelta(days=1))  # 퇴직일(퇴사일 다음 날)의 3개월 전
    out = []
    while cur <= r:
        last = date(cur.year, cur.month, calendar.monthrange(cur.year, cur.month)[1])
        end = min(last, r)
        days = (end - cur).days + 1
        dim = last.day
        out.append({"month": f"{cur.year}-{cur.month:02d}", "amount": monthly_pay * days // dim, "days": days})
        cur = end + timedelta(days=1)
    return out


OK_ACC = [{"name": "메일", "status": "회수완료"}, {"name": "ERP", "status": "회수완료"}, {"name": "VPN", "status": "회수완료"}]
OK_EQ = [{"name": "노트북", "status": "회수완료"}, {"name": "출입카드", "status": "회수완료"}]
NOT_REPORTED = {"health": "미신고", "pension": "미신고", "employment": "미신고", "industrial": "미신고"}
SEV = {"type": "퇴직금"}


def emp(eid, name, dept, hire, wage, granted, used, resign, plan, mult=1.3, **kw):
    pay = int(wage * mult) // 10000 * 10000
    e = {"employee_id": eid, "name": name, "department": dept, "hire_date": hire, "status": "재직",
         "hr_resign_date": None, "monthly_ordinary_wage": wage, "leave": {"granted": granted, "used": used},
         "wages_last_3m": wages_3m(resign, pay), "bonus_12m": 0, "bonus_regular": True, "prev_year_leave_pay": 0,
         "retirement_plan": plan, "accounts": OK_ACC, "equipment": OK_EQ, "handover_done": True,
         "report_status": dict(NOT_REPORTED), "loss_code": None, "settlement": None}
    e.update(kw)
    return e


EMPLOYEES = [
    emp("E001", "박지훈", "개발팀", "2023-06-01", 3135000, 15, 10, "2026-12-31", SEV),
    emp("E002", "최하늘", "마케팅팀", "2026-02-16", 2508000, 10, 6, "2026-12-15", SEV),
    emp("E003", "정다은", "영업팀", "2022-03-02", 2926000, 15, 12, "2026-12-31", SEV),
    emp("E004", "오세진", "디자인팀", "2025-09-01", 2717000, 11, 4, "2026-12-31", SEV, mult=1.0),
    emp("E005", "한도윤", "재무팀", "2021-01-04", 3344000, 15, 15, "2026-10-20", SEV, hr_resign_date="2026-10-20"),
    emp("E006", "강서연", "인사팀", "2022-07-01", 3135000, 15, 8, "2026-12-31",
        {"type": "DC", "annual_wage_total": 48000000, "dc_paid": 2500000}),
    emp("E007", "윤재호", "IT인프라팀", "2020-05-11", 3553000, 15, 9, "2026-12-31", SEV,
        accounts=[{"name": "메일", "status": "회수완료"}, {"name": "ERP", "status": "미회수"}, {"name": "VPN", "status": "미회수"}],
        equipment=[{"name": "노트북", "status": "미회수"}, {"name": "출입카드", "status": "회수완료"}], handover_done=False),
    emp("E008", "김민수", "개발팀", "2021-09-01", 3135000, 15, 6, "2026-12-31", SEV),
    emp("E009", "김민수", "영업팀", "2024-02-01", 2717000, 15, 13, "2026-12-31", SEV),
    emp("E010", "송유진", "총무팀", "2023-03-02", 2717000, 15, 10, "2026-12-31", SEV),
    emp("E011", "임태성", "생산팀", "2019-04-01", 3344000, 15, 7, "2026-12-31", SEV, hr_resign_date="2026-12-30",
        bonus_12m=6000000, prev_year_leave_pay=1200000),
    # 상여가 있지만 지급조건이 없는 일회성 상여(bonus_regular=false)라 평균임금에 넣지 않는 사례
    emp("E012", "노지호", "물류팀", "2018-08-16", 3135000, 15, 5, "2026-12-31", {"type": "DB"},
        bonus_12m=2000000, bonus_regular=False),
]

if __name__ == "__main__":
    with open(ROOT / "data" / "employees.json", "w", encoding="utf-8") as f:
        json.dump({"_comment": "가상 직원 데이터(실제 개인정보 아님). 금액 단위 원. eval/build_employees.py로 생성.",
                   "employees": EMPLOYEES}, f, ensure_ascii=False, indent=1)
    print(len(EMPLOYEES), "명 저장")
