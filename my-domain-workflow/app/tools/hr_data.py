"""가상 직원 데이터와 모의 인사·급여 시스템.

기본 값은 data/employees.json, 반영한 변경은 SQLite hr_changes에 쌓는다(파일은 고치지 않는다).
"""
from __future__ import annotations

import json
from functools import lru_cache

from .. import config


@lru_cache(maxsize=1)
def _load() -> list[dict]:
    with open(config.EMPLOYEES_PATH, encoding="utf-8") as f:
        return json.load(f)["employees"]


def all_employees() -> list[dict]:
    return _load()


def get_employee(employee_id: str) -> dict | None:
    for e in _load():
        if e["employee_id"].lower() == str(employee_id).strip().lower():
            return e
    return None


def find_employees(query: str) -> list[dict]:
    """사번(정확히 일치) 또는 이름(부분 일치)으로 찾는다."""
    q = (query or "").strip()
    if not q:
        return []
    by_id = [e for e in _load() if e["employee_id"].lower() == q.lower()]
    if by_id:
        return by_id
    return [e for e in _load() if q in e["name"] or e["name"] in q]


def summary(e: dict) -> dict:
    return {"employee_id": e["employee_id"], "name": e["name"], "department": e["department"],
            "hire_date": e["hire_date"], "hr_resign_date": e["hr_resign_date"],
            "retirement_plan": e["retirement_plan"]["type"]}


def current_view(store, employee_id: str) -> dict | None:
    """모의 인사·급여 시스템의 현재 값(평평한 한글 키). 반영 기록이 있으면 그 값을 덮어쓴다."""
    e = get_employee(employee_id)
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
