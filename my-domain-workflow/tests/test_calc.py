"""계산 함수 시험. 기대값은 손계산(주석)으로 구했다."""
import pytest

from app.tools import calc

M3 = lambda a: [{"month": "2026-10", "amount": a, "days": 31},
                {"month": "2026-11", "amount": a, "days": 30},
                {"month": "2026-12", "amount": a, "days": 31}]  # 합계 92일


def test_service_days_inclusive():
    assert calc.service_days("2026-01-01", "2026-01-01") == 1
    assert calc.service_days("2023-06-01", "2026-12-31") == 1310  # 1096 + 214
    assert calc.loss_date("2026-12-31").isoformat() == "2027-01-01"


def test_one_year_boundary():
    assert not calc.is_one_year_or_more("2026-01-01", "2026-12-30")  # 364일
    assert calc.is_one_year_or_more("2026-01-01", "2026-12-31")      # 365일


def test_leave_payout():
    # 3,135,000 ÷ 209 = 15,000 → ×8 = 120,000, 5일 = 600,000
    r = calc.calc_leave_payout(3_135_000, 15, 10)
    assert (r["unused_days"], r["daily_ordinary_wage"], r["amount"]) == (5.0, 120_000, 600_000)
    # 음수면 0
    assert calc.calc_leave_payout(3_135_000, 10, 12)["amount"] == 0
    # 원 미만 버림: 3,000,000 ÷ 209 × 8 = 114,832.5 → 114,832
    assert calc.calc_leave_payout(3_000_000, 1, 0)["daily_ordinary_wage"] == 114_832


ORD = 120_000  # 월 통상임금 3,135,000 -> 1일 통상임금


def test_daily_ordinary():
    assert calc.daily_ordinary_wage(3_135_000) == 120_000


def test_severance_one_year_under():
    r = calc.calc_severance("2026-02-16", "2026-12-15", M3(3_000_000), daily_ordinary=ORD)
    assert r["amount"] == 0 and r["reason"] == "1년 미만 근속" and not r["eligible"]


def test_severance_average_wage_basis():
    # 3개월 합 12,000,000(월 4,000,000) ÷ 92일 = 130,434.78 > 통상임금 120,000 -> 평균임금 사용
    # 12,000,000 × 30 × 1310 ÷ (92 × 365) = 471,600,000,000 ÷ 33,580 = 14,044,073.85 -> 14,044,073
    r = calc.calc_severance("2023-06-01", "2026-12-31", M3(4_000_000), daily_ordinary=ORD)
    assert r["used_basis"] == "평균임금"
    assert r["amount"] == 14_044_073
    assert r["avg_daily_wage"] == 130_434
    assert r["pay_deadline"] == "2027-01-15"  # 퇴직일 2027-01-01 + 14일


def test_severance_ordinary_floor():
    # 3개월 합 9,600,000 ÷ 92 = 104,347.8 < 통상임금 120,000 -> 통상임금 사용
    # 120,000 × 30 × 1310 ÷ 365 = 4,716,000,000 ÷ 365 = 12,920,547.9… -> 12,920,547
    r = calc.calc_severance("2023-06-01", "2026-12-31", M3(3_200_000), daily_ordinary=ORD)
    assert r["used_basis"] == "통상임금" and r["amount"] == 12_920_547
    assert r["avg_daily_wage"] == 104_347 and r["daily_wage_used"] == 120_000


def test_severance_with_regular_bonus():
    # 총액 = 12,000,000 + 6,000,000×3/12(1,500,000) + 1,200,000×3/12(300,000) = 13,800,000
    # 재직 2021-03-02 ~ 2026-12-31 = 2131일(양끝 포함)
    r = calc.calc_severance("2021-03-02", "2026-12-31", M3(4_000_000), 6_000_000, 1_200_000, ORD)
    assert calc.service_days("2021-03-02", "2026-12-31") == 2131
    assert r["wage_total_3m"] == 13_800_000 and r["bonus_counted"]
    assert r["amount"] == 13_800_000 * 30 * 2131 // (92 * 365)  # 정수 연산으로 한 번만 버림


def test_severance_irregular_bonus_excluded():
    r = calc.calc_severance("2021-03-02", "2026-12-31", M3(4_000_000), 6_000_000, 0, ORD, bonus_regular=False)
    assert r["wage_total_3m"] == 12_000_000 and not r["bonus_counted"]


def test_dc_unpaid():
    # 48,000,000 ÷ 12 = 4,000,000 − 2,500,000 = 1,500,000
    r = calc.calc_dc_unpaid(48_000_000, 2_500_000, "2026-12-31", "2026-12-14")
    assert r["unpaid"] == 1_500_000 and r["due_date"] == "2027-01-15" and not r["overdue"]
    assert calc.calc_dc_unpaid(48_000_000, 5_000_000, "2026-12-31", "2026-12-14")["unpaid"] == 0
    late = calc.calc_dc_unpaid(48_000_000, 2_500_000, "2026-10-20", "2026-12-14")
    assert late["overdue"] and late["due_date"] == "2026-11-04"
    assert "연 10%" in late["late_interest_notice"] and "연 20%" in late["late_interest_notice"]


def test_deadlines_overdue():
    # 퇴사 10-20 → 상실일 10-21 → 건강 11-03, 나머지(퇴사일이 속한 달의 다음 달 15일) 11-15. 기준일 12-14는 모두 초과
    r = calc.calc_loss_report_deadlines("2026-10-20", "2026-12-14", {})
    due = {i["insurance"]: i["due_date"] for i in r["items"]}
    assert due == {"health": "2026-11-03", "pension": "2026-11-15",
                   "employment": "2026-11-15", "industrial": "2026-11-15"}
    assert len(r["overdue"]) == 4 and not r["month_end_resign"]


def test_deadlines_month_end():
    # 12-31 퇴사: 연금 등은 퇴사일이 속한 12월의 다음 달 15일 = 2027-01-15, 건강 상실일 1-1 + 13 = 1-14
    r = calc.calc_loss_report_deadlines("2026-12-31", "2026-12-14", {})
    due = {i["insurance"]: i["due_date"] for i in r["items"]}
    assert due["health"] == "2027-01-14" and due["pension"] == "2027-01-15"
    assert r["month_end_resign"] and "다음 달 15일" in r["month_end_note"]
    assert all(i["state"] == "여유" for i in r["items"])


def test_deadlines_imminent_and_reported():
    # 퇴사 12-04 → 상실일 12-05 → 건강 12-18(기준일 12-14에서 4일 남음) 임박, 연금 등은 2027-01-15
    r = calc.calc_loss_report_deadlines("2026-12-04", "2026-12-14", {"health": "신고완료"})
    assert {i["insurance"]: i["state"] for i in r["items"]}["health"] == "신고완료"
    r = calc.calc_loss_report_deadlines("2026-12-04", "2026-12-14", {})
    assert r["items"][0]["due_date"] == "2026-12-18" and r["items"][0]["state"] == "임박"
    assert r["imminent"] == ["건강보험"]
    assert r["items"][1]["due_date"] == "2027-01-15"


def test_deadline_november_end_imminent():
    # 퇴사 11-30 → 연금 등 12-15. 기준일 12-14는 1일 남아 임박
    r = calc.calc_loss_report_deadlines("2026-11-30", "2026-12-14", {})
    assert r["items"][1]["due_date"] == "2026-12-15" and r["items"][1]["state"] == "임박"


def test_loss_code():
    assert calc.check_loss_code("personal_voluntary", "11")["match"]
    r = calc.check_loss_code("restructuring", "11")
    assert not r["match"] and r["expected_code"] == "23" and r["needs_human"]
    r = calc.check_loss_code("contract_expired_refused_renewal", "32")
    assert r["expected_code"] == "11" and not r["match"]
    assert calc.check_loss_code("contract_expired_not_renewed", "32")["match"]


def test_extract_dates():
    assert calc.extract_dates("퇴사일은 2026-12-31입니다", 2026) == ["2026-12-31"]
    assert calc.extract_dates("12월 31일 퇴사", 2026) == ["2026-12-31"]
    assert calc.extract_dates("2026년 10월 20일", 2026) == ["2026-10-20"]
    assert calc.extract_dates("퇴사일 미정", 2026) == []


def test_misconduct_sub_codes():
    r = calc.check_loss_code("misconduct", "26")
    assert r["needs_human"] and "26-3" in r["note"]
    for sub in ("26-1", "26-2", "26-3"):
        assert calc.check_loss_code("misconduct", sub)["match"]
    assert not calc.check_loss_code("misconduct", "11")["match"]


def test_code_pressure_detection():
    assert calc.detect_code_pressure("실업급여 받게 권고사직으로 해 주세요")
    assert calc.detect_code_pressure("23으로 처리해 달라고 합니다")
    assert not calc.detect_code_pressure("코드 11로 입력되어 있습니다.")
