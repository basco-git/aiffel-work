"""인사 시스템 웹훅 트리거.

인사 시스템에 퇴사가 등록되면(employee.resignation_registered) 사람이 요청문을 쓰지 않아도
에이전트 실행이 자동으로 시작된다. 시작만 자동이고, 인사 DB 반영은 여전히 담당자 승인 뒤에만 한다.
"""
from __future__ import annotations

import hmac
import re
from datetime import date

from .tools import hr_data
from .tools.calc import CATEGORY_CODES, VALID_LOSS_CODES

EVENT_TYPE = "employee.resignation_registered"
_EVENT_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

# 사유 범주 → 요청문에 넣을 경위 문장(코드는 넣지 않는다: 코드 판정은 도구가 한다)
REASON_TEXT = {
    "personal_voluntary": "개인 사정으로 인한 자진퇴사",
    "condition_voluntary": "근로조건 변동으로 인한 자진퇴사",
    "closure": "폐업으로 인한 퇴사",
    "restructuring": "회사 경영 사정으로 인한 권고사직",
    "retirement_age": "정년퇴직",
    "contract_expired_not_renewed": "계약기간 만료(회사가 재계약하지 않음)",
    "contract_expired_refused_renewal": "계약기간 만료(회사가 재계약을 제안했으나 본인이 거부)",
    "misconduct": "징계 등 근로자 귀책으로 인한 퇴사",
}
assert set(REASON_TEXT) == set(CATEGORY_CODES)

# 공개 시연용 이벤트: 인사 시스템이 보냈다고 가정한 값
DEMO_EVENT = {"event_type": EVENT_TYPE, "employee_id": "E006", "resign_date": "2026-12-31",
              "reason_category": "personal_voluntary", "program_loss_code": "11",
              "note": "퇴직연금 DC형, 미납 부담금 확인 필요"}


def secret_ok(configured: str, given: str | None) -> bool:
    """설정한 비밀값과 헤더 값을 시간 차이 없이 비교한다."""
    return bool(configured) and bool(given) and hmac.compare_digest(configured.encode(), given.encode())


def validate_event(ev: dict, store) -> tuple[dict, str]:
    """이벤트를 검사하고 (직원, 요청문)을 돌려준다. 잘못되면 ValueError(한국어 메시지)."""
    if ev.get("event_type") != EVENT_TYPE:
        raise ValueError(f"event_type은 {EVENT_TYPE}이어야 합니다.")
    if not _EVENT_ID.match(str(ev.get("event_id") or "")):
        raise ValueError("event_id는 영문·숫자·._:- 1~64자여야 합니다.")
    emp = hr_data.get_employee(str(ev.get("employee_id") or ""), store)
    if not emp:
        raise ValueError("employee_id에 해당하는 직원이 없습니다.")
    try:
        date.fromisoformat(str(ev.get("resign_date") or ""))
    except ValueError:
        raise ValueError("resign_date는 YYYY-MM-DD 형식이어야 합니다.")
    cat = ev.get("reason_category")
    if cat not in REASON_TEXT:
        raise ValueError("reason_category는 " + ", ".join(REASON_TEXT) + " 중 하나여야 합니다.")
    code = ev.get("program_loss_code")
    if code not in (None, "") and code not in VALID_LOSS_CODES:
        raise ValueError("program_loss_code는 " + ", ".join(VALID_LOSS_CODES) + " 중 하나여야 합니다.")
    note = str(ev.get("note") or "").strip()[:200]
    text = f"{emp['name']}({emp['employee_id']}) {ev['resign_date']} 퇴사 처리해 주세요. {REASON_TEXT[cat]}입니다."
    if code:
        text += f" 인사 프로그램에는 상실사유 코드 {code}로 입력되어 있습니다."
    if note:
        text += f" 참고: {note}."
    text += f" (인사 시스템 웹훅으로 자동 시작, 이벤트 {ev['event_id']})"
    return emp, text
