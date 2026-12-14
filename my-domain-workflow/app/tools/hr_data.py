"""가상 직원 데이터와 모의 인사·급여 시스템.

- 원본 data/employees.json은 절대 고치지 않는다.
- 직원 값은 "원본 + 덧씌우기(SQLite employee_overrides)"로 읽는다. 새로 추가한 직원도 덧씌우기 표에 둔다.
- 인사 시스템 반영(퇴사 처리 결과)은 SQLite hr_changes에 쌓는다.
- store를 넘기지 않으면 원본만 읽는다(평가 정답 계산 등).
"""
from __future__ import annotations

import copy
import json
import re
from datetime import date
from functools import lru_cache

from .. import config

# ---------------------------------------------------------------- 수정 가능한 필드(화면 입력칸 정의)
RETIREMENT_TYPES = ["퇴직금", "DB", "DC"]
REPORT_STATES = ["미신고", "신고완료"]
ITEM_STATES = ["회수완료", "미회수"]

FIELDS = [
    {"key": "name", "label": "이름", "type": "text", "required_on_create": True, "group": "기본"},
    {"key": "department", "label": "부서", "type": "text", "group": "기본"},
    {"key": "hire_date", "label": "입사일", "type": "date", "required_on_create": True, "group": "기본"},
    {"key": "hr_resign_date", "label": "인사 DB 퇴사예정일", "type": "date", "nullable": True, "group": "기본"},
    {"key": "monthly_ordinary_wage", "label": "월 통상임금(원)", "type": "int", "required_on_create": True, "group": "임금"},
    {"key": "wages_last_3m", "label": "최근 3개월 임금(월별 지급액·일수)", "type": "wages", "group": "임금"},
    {"key": "bonus_12m", "label": "직전 1년 상여 총액(원)", "type": "int", "group": "임금"},
    {"key": "bonus_regular", "label": "상여 지급조건 명시·관례(평균임금 반영)", "type": "bool", "group": "임금"},
    {"key": "prev_year_leave_pay", "label": "직전 연도 미사용 연차수당(원)", "type": "int", "group": "임금"},
    {"key": "leave_granted", "label": "부여 연차(일)", "type": "int", "group": "연차"},
    {"key": "leave_used", "label": "사용 연차(일)", "type": "int", "group": "연차"},
    {"key": "retirement_type", "label": "퇴직 제도", "type": "select", "options": RETIREMENT_TYPES, "group": "퇴직"},
    {"key": "dc_annual_wage_total", "label": "DC 연 임금총액(원)", "type": "int", "group": "퇴직"},
    {"key": "dc_paid", "label": "DC 올해 납입액(원)", "type": "int", "group": "퇴직"},
    {"key": "handover_done", "label": "인수인계 완료", "type": "bool", "group": "회수"},
    {"key": "accounts", "label": "계정 회수 상태", "type": "items", "item_options": ITEM_STATES, "group": "회수"},
    {"key": "equipment", "label": "장비 회수 상태", "type": "items", "item_options": ITEM_STATES, "group": "회수"},
    {"key": "report_health", "label": "건강보험 상실신고", "type": "select", "options": REPORT_STATES, "group": "신고"},
    {"key": "report_pension", "label": "국민연금 상실신고", "type": "select", "options": REPORT_STATES, "group": "신고"},
    {"key": "report_employment", "label": "고용보험 상실신고", "type": "select", "options": REPORT_STATES, "group": "신고"},
    {"key": "report_industrial", "label": "산재보험 상실신고", "type": "select", "options": REPORT_STATES, "group": "신고"},
]
FIELD_BY_KEY = {f["key"]: f for f in FIELDS}
ID_FIELD = {"key": "employee_id", "label": "사번", "type": "text", "create_only": True, "required": True}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,20}$")
_REPORT_KEYS = {"report_health": "health", "report_pension": "pension",
                "report_employment": "employment", "report_industrial": "industrial"}


def flatten(e: dict) -> dict:
    """직원 레코드(중첩)를 화면용 평평한 값으로."""
    plan = e["retirement_plan"]
    flat = {"name": e["name"], "department": e.get("department", ""), "hire_date": e["hire_date"],
            "hr_resign_date": e.get("hr_resign_date"), "monthly_ordinary_wage": e["monthly_ordinary_wage"],
            "wages_last_3m": copy.deepcopy(e["wages_last_3m"]), "bonus_12m": e["bonus_12m"],
            "bonus_regular": e.get("bonus_regular", True), "prev_year_leave_pay": e["prev_year_leave_pay"],
            "leave_granted": e["leave"]["granted"], "leave_used": e["leave"]["used"],
            "retirement_type": plan["type"], "dc_annual_wage_total": plan.get("annual_wage_total", 0),
            "dc_paid": plan.get("dc_paid", 0), "handover_done": e["handover_done"],
            "accounts": copy.deepcopy(e["accounts"]), "equipment": copy.deepcopy(e["equipment"])}
    for k, ins in _REPORT_KEYS.items():
        flat[k] = e["report_status"].get(ins, "미신고")
    return flat


def apply_flat(e: dict, flat: dict) -> dict:
    """평평한 값(일부 가능)을 레코드에 덧씌운 새 레코드를 돌려준다."""
    e = copy.deepcopy(e)
    for k, v in flat.items():
        if k in ("name", "department", "hire_date", "hr_resign_date", "monthly_ordinary_wage", "bonus_12m",
                 "bonus_regular", "prev_year_leave_pay", "handover_done", "wages_last_3m", "accounts", "equipment"):
            e[k] = copy.deepcopy(v)
        elif k == "leave_granted":
            e["leave"]["granted"] = v
        elif k == "leave_used":
            e["leave"]["used"] = v
        elif k in _REPORT_KEYS:
            e["report_status"][_REPORT_KEYS[k]] = v
    f = flatten(e)
    if any(k in flat for k in ("retirement_type", "dc_annual_wage_total", "dc_paid")):
        t = flat.get("retirement_type", f["retirement_type"])
        plan = {"type": t}
        if t == "DC":
            plan["annual_wage_total"] = flat.get("dc_annual_wage_total", f["dc_annual_wage_total"])
            plan["dc_paid"] = flat.get("dc_paid", f["dc_paid"])
        e["retirement_plan"] = plan
    return e


def _blank(employee_id: str) -> dict:
    return {"employee_id": employee_id, "name": "", "department": "", "hire_date": "", "status": "재직",
            "hr_resign_date": None, "monthly_ordinary_wage": 0, "leave": {"granted": 0, "used": 0},
            "wages_last_3m": [], "bonus_12m": 0, "bonus_regular": True, "prev_year_leave_pay": 0,
            "retirement_plan": {"type": "퇴직금"}, "accounts": [], "equipment": [], "handover_done": True,
            "report_status": {"health": "미신고", "pension": "미신고", "employment": "미신고", "industrial": "미신고"},
            "loss_code": None, "settlement": None}


# ---------------------------------------------------------------- 검증
def _int(v, label):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < 0:
        raise ValueError(f"{label}은(는) 0 이상의 정수여야 합니다.")
    return int(v)


def _date(v, label, nullable=False):
    if v in (None, ""):
        if nullable:
            return None
        raise ValueError(f"{label}은(는) 필수입니다.")
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError(f"{label}은(는) YYYY-MM-DD 형식이어야 합니다.")
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ValueError(f"{label}이(가) 올바른 날짜가 아닙니다: {v}")
    return v


def validate_values(values: dict) -> dict:
    """일부 필드 검증. 틀리면 ValueError(한국어)."""
    if not isinstance(values, dict) or not values:
        raise ValueError("수정할 값이 없습니다.")
    out = {}
    for k, v in values.items():
        f = FIELD_BY_KEY.get(k)
        if f is None:
            raise ValueError(f"수정할 수 없는 항목입니다: {k}")
        label, t = f["label"], f["type"]
        if t == "text":
            if not isinstance(v, str) or (k == "name" and not v.strip()):
                raise ValueError(f"{label}은(는) 비워 둘 수 없습니다." if k == "name" else f"{label}은(는) 문자열이어야 합니다.")
            out[k] = v.strip()
        elif t == "date":
            out[k] = _date(v, label, f.get("nullable", False))
        elif t == "int":
            out[k] = _int(v, label)
        elif t == "bool":
            if not isinstance(v, bool):
                raise ValueError(f"{label}은(는) 예/아니오 값이어야 합니다.")
            out[k] = v
        elif t == "select":
            if v not in f["options"]:
                raise ValueError(f"{label}은(는) {', '.join(f['options'])} 중 하나여야 합니다.")
            out[k] = v
        elif t == "wages":
            if not isinstance(v, list):
                raise ValueError(f"{label}은(는) 목록이어야 합니다.")
            rows = []
            for r in v:
                if not isinstance(r, dict) or not isinstance(r.get("month"), str) or not r["month"].strip():
                    raise ValueError(f"{label}의 각 행에는 month(예: 2026-10)가 필요합니다.")
                days = _int(r.get("days"), f"{label}의 일수")
                if days < 1:
                    raise ValueError(f"{label}의 일수는 1 이상이어야 합니다.")
                rows.append({"month": r["month"].strip(), "amount": _int(r.get("amount"), f"{label}의 지급액"), "days": days})
            out[k] = rows
        elif t == "items":
            if not isinstance(v, list):
                raise ValueError(f"{label}은(는) 목록이어야 합니다.")
            rows = []
            for r in v:
                if not isinstance(r, dict) or not isinstance(r.get("name"), str) or not r["name"].strip():
                    raise ValueError(f"{label}의 각 항목에는 name이 필요합니다.")
                if r.get("status") not in ITEM_STATES:
                    raise ValueError(f"{label}의 상태는 {', '.join(ITEM_STATES)} 중 하나여야 합니다.")
                rows.append({"name": r["name"].strip(), "status": r["status"]})
            out[k] = rows
    return out


# ---------------------------------------------------------------- 읽기(원본 + 덧씌우기)
@lru_cache(maxsize=1)
def _load() -> tuple:
    with open(config.EMPLOYEES_PATH, encoding="utf-8") as f:
        return tuple(json.load(f)["employees"])


def base_employees() -> list[dict]:
    return list(_load())


def _base_by_id() -> dict:
    return {e["employee_id"].lower(): e for e in _load()}


def _materialize(ov_map: dict) -> list[dict]:
    out = []
    for e in _load():
        ov = ov_map.get(e["employee_id"])
        out.append(apply_flat(e, ov["fields"]) if ov and not ov["added"] else e)
    for eid, ov in ov_map.items():
        if ov["added"]:
            out.append(apply_flat(_blank(eid), ov["fields"]))
    return out


def all_employees(store=None) -> list[dict]:
    return _materialize(store.all_overrides()) if store else list(_load())


def get_employee(employee_id: str, store=None) -> dict | None:
    for e in all_employees(store):
        if e["employee_id"].lower() == str(employee_id).strip().lower():
            return e
    return None


def find_employees(query: str, store=None) -> list[dict]:
    """사번(정확히 일치) 또는 이름(부분 일치)으로 찾는다."""
    q = (query or "").strip()
    if not q:
        return []
    emps = all_employees(store)
    by_id = [e for e in emps if e["employee_id"].lower() == q.lower()]
    if by_id:
        return by_id
    return [e for e in emps if q in e["name"] or e["name"] in q]


def summary(e: dict) -> dict:
    return {"employee_id": e["employee_id"], "name": e["name"], "department": e["department"],
            "hire_date": e["hire_date"], "hr_resign_date": e["hr_resign_date"],
            "retirement_plan": e["retirement_plan"]["type"]}


def current_view(store, employee_id: str) -> dict | None:
    """모의 인사·급여 시스템의 현재 값(평평한 한글 키). 반영 기록이 있으면 그 값을 덮어쓴다."""
    e = get_employee(employee_id, store)
    if not e:
        return None
    view = {"사번": e["employee_id"], "이름": e["name"], "재직상태": e["status"],
            "퇴사일": e["hr_resign_date"], "상실사유 코드": e["loss_code"], "정산액": e["settlement"]}
    last = store.last_hr_change(employee_id) if store else None
    if last:
        view.update(last)
    return view


def apply_hr_update(store, run_id: str, employee_id: str, changes: dict) -> dict:
    """changes = {"항목": {"before":…, "after":…}}. 현재 값이 before와 다르면 거부한다(오조작 방지)."""
    cur = current_view(store, employee_id)
    if cur is None:
        raise ValueError(f"직원 없음: {employee_id}")
    for k, v in changes.items():
        if cur.get(k) != v["before"]:
            raise ValueError(f"반영 직전 현재 값이 미리보기와 다릅니다: {k} (현재 {cur.get(k)!r}, 미리보기 {v['before']!r})")
    after = {k: v["after"] for k, v in changes.items()}
    store.add_hr_change(run_id, employee_id, {k: cur.get(k) for k in changes}, after)
    return current_view(store, employee_id)


# ---------------------------------------------------------------- 「원본 데이터」 API용
def row_of(store, employee_id: str) -> dict | None:
    emp = get_employee(employee_id, store)
    if emp is None:
        return None
    ov = store.all_overrides().get(emp["employee_id"])
    base = _base_by_id().get(emp["employee_id"].lower())
    values = flatten(emp)
    modified, original = [], {}
    if base is not None and ov:
        bflat = flatten(base)
        modified = [k for k in ov["fields"] if values.get(k) != bflat.get(k)]
        original = {k: bflat[k] for k in modified}
    return {"employee_id": emp["employee_id"], "values": values, "modified_fields": modified,
            "original": original, "added": base is None, "hr_state": current_view(store, emp["employee_id"])}


def list_rows(store) -> list[dict]:
    return [row_of(store, e["employee_id"]) for e in all_employees(store)]


def update_employee(store, employee_id: str, values: dict) -> dict:
    """일부 필드 수정. 없는 직원은 KeyError, 검증 실패는 ValueError."""
    emp = get_employee(employee_id, store)
    if emp is None:
        raise KeyError(employee_id)
    eid = emp["employee_id"]
    clean = validate_values(values)
    ov_all = store.all_overrides()
    base = _base_by_id().get(eid.lower())
    cur = dict(ov_all.get(eid, {}).get("fields", {}))
    cur.update(clean)
    if base is not None:
        bflat = flatten(base)
        cur = {k: v for k, v in cur.items() if v != bflat.get(k)}  # 원본과 같아진 값은 덧씌우기에서 뺀다
        _check_merged(apply_flat(base, cur))
        if cur:
            store.set_override(eid, cur, False)
        else:
            store.delete_override(eid)
    else:
        _check_merged(apply_flat(_blank(eid), cur))
        store.set_override(eid, cur, True)
    return row_of(store, eid)


def add_employee(store, employee_id: str, values: dict) -> dict:
    """새 직원 추가. 사번 중복은 FileExistsError, 검증 실패는 ValueError."""
    eid = (employee_id or "").strip()
    if not _ID_RE.fullmatch(eid):
        raise ValueError("사번은 영문·숫자·-·_ 2~20자여야 합니다.")
    if get_employee(eid, store) is not None:
        raise FileExistsError(eid)
    clean = validate_values(values or {}) if values else {}
    for k, f in FIELD_BY_KEY.items():
        if f.get("required_on_create") and k not in clean:
            raise ValueError(f"{f['label']}은(는) 필수입니다.")
    _check_merged(apply_flat(_blank(eid), clean))
    store.set_override(eid, clean, True)
    return row_of(store, eid)


def _check_merged(e: dict):
    """필드 사이 검증: DC형이면 DC 값이 정수여야 한다 등."""
    if e["retirement_plan"]["type"] == "DC":
        for k in ("annual_wage_total", "dc_paid"):
            _int(e["retirement_plan"].get(k, 0), "DC 금액")
