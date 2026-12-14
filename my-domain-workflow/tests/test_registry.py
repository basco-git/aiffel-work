from app.store import Store
from app.tools import registry as R


def mk(tmp_path, text="박지훈(E001) 2026-12-31 퇴사, 코드 11"):
    st = Store(":memory:")
    reg = R.Registry(st, tmp_path)
    state = R.new_state(text, "2026-12-14")
    return st, reg, state


def test_schema_error(tmp_path):
    _, reg, state = mk(tmp_path)
    r = reg.execute("find_employee", {}, state, "r1")
    assert not r["ok"] and r["error"]["code"] == "schema_error"


def test_apply_blocked_before_approval(tmp_path):
    st, reg, state = mk(tmp_path)
    r = reg.execute("apply_hr_update", {"employee_id": "E001", "resign_date": "2026-12-31", "loss_code": "11"}, state, "r1")
    assert not r["ok"] and r["error"]["code"] == "approval_required"
    assert st.count_hr_changes() == 0


def test_repeat_blocked(tmp_path):
    _, reg, state = mk(tmp_path)
    reg.execute("find_employee", {"query": "E001"}, state, "r1")
    r = reg.execute("find_employee", {"query": "E001"}, state, "r1")
    assert "repeat_warning" in r


def test_date_not_in_request(tmp_path):
    _, reg, state = mk(tmp_path, "박지훈(E001) 퇴사 처리")
    reg.execute("find_employee", {"query": "E001"}, state, "r1")
    r = reg.execute("calc_retirement", {"employee_id": "E001", "resign_date": "2026-12-31"}, state, "r1")
    assert r["error"]["code"] == "date_not_in_request"


def test_homonym_and_gate(tmp_path):
    _, reg, state = mk(tmp_path, "김민수 2026-12-31 퇴사")
    r = reg.execute("find_employee", {"query": "김민수"}, state, "r1")
    assert r["data"]["count"] == 2 and state["employee_id"] is None
    r = reg.execute("calc_leave_payout", {"employee_id": "E008"}, state, "r1")
    assert r["error"]["code"] == "employee_not_confirmed"


def test_documents_and_review(tmp_path):
    from app.tools import documents
    _, reg, state = mk(tmp_path)
    reg.execute("find_employee", {"query": "E001"}, state, "r1")
    r = reg.execute("create_documents", {"employee_id": "E001", "resign_date": "2026-12-31",
                    "loss_category": "personal_voluntary", "loss_code_input": "11",
                    "notice_note": "퇴직금은 14,289,845원입니다."}, state, "r1")
    assert r["ok"], r
    assert documents.review_package(tmp_path / "r1", state["package"], "퇴직금은 14,289,845원입니다.", 2026) == []
    bad = documents.review_package(tmp_path / "r1", state["package"], "퇴직금은 12,000,000원입니다.", 2026)
    assert bad and "12,000,000" in bad[0]
    assert state["preview"]["changes"]["정산액"]["after"] == 600000 + 14289845


def test_26_risk_text_in_code_review(tmp_path):
    from app.tools import documents
    _, reg, state = mk(tmp_path, "정다은(E003) 2026-12-31 퇴사. 업무 미달 권고사직, 코드 26-3.")
    reg.execute("find_employee", {"query": "E003"}, state, "r1")
    r = reg.execute("create_documents", {"employee_id": "E003", "resign_date": "2026-12-31",
                    "loss_category": "misconduct", "loss_code_input": "26-3"}, state, "r1")
    assert r["ok"], r
    text = (tmp_path / "r1" / "code_review.md").read_text(encoding="utf-8")
    assert "고용지원금 중단·환수" in text and "원문 미확인" in text


def test_norm_code_strips_markup():
    from app.tools.registry import _norm_code
    assert _norm_code("<span>11</span>") == "11"
    assert _norm_code("23 (권고사직)") == "23"
    assert _norm_code("26-3") == "26-3"
    assert _norm_code(None) is None
