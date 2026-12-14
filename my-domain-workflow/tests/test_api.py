import time

import pytest

from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from app.store import Store
from tests.fake_llm import FakeLLM, s1_script

REQ = "박지훈(E001) 2026-12-31 자로 퇴사합니다. 개인 사정 자진퇴사이고 상실사유 코드 11입니다."


def client(tmp_path, script):
    st = Store(":memory:")
    app = create_app(st, lambda s: FakeLLM(script), sync=True, runs_dir=tmp_path)
    return TestClient(app), st


def test_full_flow(tmp_path):
    c, st = client(tmp_path, s1_script())
    assert c.get("/api/health").json()["ok"]
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14",
                                    "settings": {"provider": "custom", "base_url": "https://x.test/v1", "model": "m",
                                                 "api_key": "KEY-ABC"}}).json()["run_id"]
    d = c.get(f"/api/runs/{rid}").json()
    assert d["run"]["status"] == "waiting_approval" and d["run"]["employee_id"] == "E001"
    assert d["pending"]["type"] == "approval" and d["pending"]["preview"]["employee_id"] == "E001"
    assert d["documents"][0]["name"] == "settlement.md"
    assert "KEY-ABC" not in c.get(f"/api/runs/{rid}").text
    assert "퇴직금" in c.get(f"/api/runs/{rid}/files/settlement.md").text
    assert c.get(f"/api/runs/{rid}/files/../../.env").status_code in (404, 405)
    assert c.get("/api/hr/E001").json()["재직상태"] == "재직"
    assert c.post(f"/api/runs/{rid}/answer", json={"answer": "x"}).status_code == 409
    assert c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"}).json() == {"ok": True}
    assert c.get("/api/hr/E001").json()["재직상태"] == "퇴사"
    assert c.get(f"/api/runs/{rid}").json()["run"]["status"] == "done"
    lst = c.get("/api/runs").json()
    assert lst[0]["run_id"] == rid and lst[0]["tokens"] > 0


def test_errors_korean(tmp_path):
    c, _ = client(tmp_path, [])
    assert c.get("/api/runs/nope").json()["detail"] == "실행을 찾을 수 없습니다."
    r = c.post("/api/runs", json={"request_text": "x", "settings": {"base_url": "http://evil.com/v1"}})
    assert r.status_code == 400 and "https" in r.json()["detail"]
    assert c.get("/api/hr/E999").status_code == 404


def test_daily_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_RUNS_PER_DAY", 1)
    c, _ = client(tmp_path, s1_script())
    assert c.post("/api/runs", json={"request_text": REQ, "settings": {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}}).status_code == 200
    r = c.post("/api/runs", json={"request_text": REQ})
    assert r.status_code == 429 and "한도" in r.json()["detail"]


def test_examples():
    c = TestClient(create_app(Store(":memory:"), sync=True))
    ex = c.get("/api/examples").json()
    assert len(ex) == 17 and {"id", "title", "request_text"} <= set(ex[0])


def test_approve_bad_edit_400_korean(tmp_path):
    c, st = client(tmp_path, s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14",
                                    "settings": {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}}).json()["run_id"]
    r = c.post(f"/api/runs/{rid}/approve", json={"decision": "approve", "edits": {"loss_code": "99"}})
    assert r.status_code == 400 and "상실사유 코드" in r.json()["detail"]
    assert st.count_hr_changes() == 0


def test_import_does_not_open_real_db(tmp_path):
    import os
    import subprocess
    import sys
    db = tmp_path / "probe.db"
    env = {**os.environ, "DB_PATH": str(db)}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run([sys.executable, "-c", "import app.main as m; m.create_app"], cwd=root, env=env, check=True)
    assert not db.exists()  # import만으로 DB를 열지 않는다


def test_startup_recovers_running_runs(tmp_path):
    st = Store(":memory:")
    st.create_run("r1", "x", "2026-12-14", {}, "t")  # status=running(서버가 꺼질 때 끊긴 실행)
    app = create_app(st, lambda s: FakeLLM([]), sync=True, runs_dir=tmp_path)
    assert st.get_run("r1")["status"] == "running"  # create_app만으로는 건드리지 않음
    with TestClient(app):
        pass
    r = st.get_run("r1")
    assert r["status"] == "paused" and "재시작" in r["error"]


def test_demo_reset(tmp_path, monkeypatch):
    c, st = client(tmp_path, s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14",
                                    "settings": {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}}).json()["run_id"]
    c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"})
    assert st.count_hr_changes() == 1 and c.get("/api/hr/E001").json()["재직상태"] == "퇴사"
    assert c.post("/api/demo/reset").json() == {"ok": True, "cleared": 1, "cleared_overrides": 0}
    assert c.get("/api/hr/E001").json()["재직상태"] == "재직"
    assert len(c.get("/api/runs").json()) == 1  # 실행 기록은 그대로
    assert c.post("/api/demo/reset").json()["cleared"] == 0
    monkeypatch.setenv("DEMO_RESET_ENABLED", "0")
    r = c.post("/api/demo/reset")
    assert r.status_code == 403 and "꺼져" in r.json()["detail"]
    assert c.put("/api/data/employees/E001", json={"values": {"leave_used": 1}}).status_code == 403
    assert c.post("/api/data/employees", json={"employee_id": "E900", "values": {}}).status_code == 403


def test_demo_reset_while_waiting_approval(tmp_path):
    c, st = client(tmp_path, s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14",
                                    "settings": {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}}).json()["run_id"]
    assert c.post("/api/demo/reset").json()["ok"]
    assert c.get(f"/api/runs/{rid}").json()["run"]["status"] == "waiting_approval"
    assert c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"}).status_code == 200
    assert c.get("/api/hr/E001").json()["재직상태"] == "퇴사"


def _hash_employees():
    import hashlib
    from app import config
    return hashlib.sha256(config.EMPLOYEES_PATH.read_bytes()).hexdigest()


def test_data_schema_and_rows(tmp_path):
    c, _ = client(tmp_path, [])
    sch = c.get("/api/data/schema").json()
    assert sch["id_field"]["key"] == "employee_id"
    keys = {f["key"]: f for f in sch["fields"]}
    assert keys["retirement_type"]["options"] == ["퇴직금", "DB", "DC"] and keys["wages_last_3m"]["type"] == "wages"
    assert keys["accounts"]["item_options"] == ["회수완료", "미회수"]
    rows = c.get("/api/data/employees").json()
    assert len(rows) == 12
    r = [x for x in rows if x["employee_id"] == "E001"][0]
    assert r["values"]["leave_granted"] == 15 and r["modified_fields"] == [] and r["added"] is False
    assert r["hr_state"]["재직상태"] == "재직"


def test_overlay_changes_calculation_and_reset_restores(tmp_path):
    before_hash = _hash_employees()
    c, st = client(tmp_path, [])
    reg = c.app.state.agent.reg
    from app.tools import registry as R

    def leave():
        state = R.new_state("E001", "2026-12-14")
        reg.execute("find_employee", {"query": "E001"}, state, "t")
        return reg.execute("calc_leave_payout", {"employee_id": "E001"}, state, "t")["data"]

    assert leave()["unused_days"] == 5 and leave()["amount"] == 600_000
    r = c.put("/api/data/employees/E001", json={"values": {"leave_used": 5}})
    assert r.status_code == 200 and r.json()["modified_fields"] == ["leave_used"]
    assert r.json()["original"] == {"leave_used": 10}
    assert leave()["unused_days"] == 10 and leave()["amount"] == 1_200_000  # 바뀐 값으로 계산
    # 원래 값으로 되돌려 입력하면 수정 표시가 사라진다
    r = c.put("/api/data/employees/E001", json={"values": {"leave_used": 10}})
    assert r.json()["modified_fields"] == []
    c.put("/api/data/employees/E001", json={"values": {"leave_used": 0, "name": "박지훈B"}})
    assert c.post("/api/demo/reset").json()["cleared_overrides"] == 1
    assert leave()["unused_days"] == 5
    assert [x for x in c.get("/api/data/employees").json() if x["employee_id"] == "E001"][0]["values"]["name"] == "박지훈"
    assert _hash_employees() == before_hash  # 원본 파일은 그대로


@pytest.mark.parametrize("values", [
    {"hire_date": "2026-13-01"}, {"hire_date": "20260101"}, {"monthly_ordinary_wage": -1},
    {"leave_used": 1.5}, {"leave_used": True}, {"retirement_type": "연금"}, {"name": "  "},
    {"report_health": "완료"}, {"bonus_12m": "많이"}, {"wages_last_3m": [{"month": "2026-10", "amount": 1, "days": 0}]},
    {"accounts": [{"name": "ERP", "status": "몰라"}]}, {"loss_code": "11"}, {},
])
def test_data_update_validation_400(tmp_path, values):
    c, _ = client(tmp_path, [])
    r = c.put("/api/data/employees/E001", json={"values": values})
    assert r.status_code == 400 and isinstance(r.json()["detail"], str)
    assert [x for x in c.get("/api/data/employees").json() if x["employee_id"] == "E001"][0]["modified_fields"] == []


def test_data_unknown_employee_404(tmp_path):
    c, _ = client(tmp_path, [])
    assert c.put("/api/data/employees/E999", json={"values": {"leave_used": 1}}).status_code == 404


def test_add_employee_and_duplicate(tmp_path):
    c, _ = client(tmp_path, [])
    reg = c.app.state.agent.reg
    from app.tools import registry as R
    body = {"employee_id": "E900", "values": {"name": "테스트직원", "hire_date": "2020-01-02",
                                               "monthly_ordinary_wage": 3135000, "leave_granted": 15, "leave_used": 5,
                                               "wages_last_3m": [{"month": "2026-10", "amount": 4070000, "days": 31},
                                                                 {"month": "2026-11", "amount": 4070000, "days": 30},
                                                                 {"month": "2026-12", "amount": 4070000, "days": 31}]}}
    r = c.post("/api/data/employees", json=body)
    assert r.status_code == 200 and r.json()["added"] is True and r.json()["values"]["name"] == "테스트직원"
    assert c.post("/api/data/employees", json=body).status_code == 409
    assert c.post("/api/data/employees", json={"employee_id": "E001", "values": {}}).status_code == 409
    assert c.post("/api/data/employees", json={"employee_id": "E901", "values": {"name": "x"}}).status_code == 400  # 필수 누락
    assert c.post("/api/data/employees", json={"employee_id": "bad id", "values": {}}).status_code == 400
    # 새 직원도 find_employee·계산이 바뀐 값으로 동작
    state = R.new_state("E900 2026-12-31 퇴사", "2026-12-14")
    assert reg.execute("find_employee", {"query": "테스트직원"}, state, "t")["data"]["employee"]["employee_id"] == "E900"
    d = reg.execute("calc_retirement", {"employee_id": "E900", "resign_date": "2026-12-31"}, state, "t")
    assert d["ok"] and d["data"]["amount"] > 0
    assert reg.execute("calc_leave_payout", {"employee_id": "E900"}, state, "t")["data"]["amount"] == 1_200_000
    # 초기화하면 사라진다
    assert c.post("/api/demo/reset").json()["cleared_overrides"] == 1
    assert len(c.get("/api/data/employees").json()) == 12


def test_new_employee_without_wages_gives_korean_error(tmp_path):
    c, _ = client(tmp_path, [])
    reg = c.app.state.agent.reg
    from app.tools import registry as R
    c.post("/api/data/employees", json={"employee_id": "E902", "values": {"name": "무자료", "hire_date": "2020-01-02", "monthly_ordinary_wage": 3000000}})
    state = R.new_state("E902 2026-12-31", "2026-12-14")
    reg.execute("find_employee", {"query": "E902"}, state, "t")
    r = reg.execute("calc_retirement", {"employee_id": "E902", "resign_date": "2026-12-31"}, state, "t")
    assert not r["ok"] and "3개월 임금 자료" in r["error"]["message"]


def test_data_rules_rows(tmp_path):
    c, _ = client(tmp_path, [])
    rules = c.get("/api/data/rules").json()
    ids = {t["id"]: t for t in rules["tables"]}
    assert {"loss_codes", "category_map", "deadlines", "formulas"} <= set(ids)
    for t in rules["tables"]:
        keys = [col["key"] for col in t["columns"]]
        assert t["rows"] and all(set(keys) <= set(r) for r in t["rows"])
    codes = {r["code"]: r for r in ids["loss_codes"]["rows"]}
    assert set(codes) >= {"11", "22", "26-3", "41"} and "미확인" in codes["41"]["status"]
    assert any("통상임금" in r["item"] for r in ids["formulas"]["rows"])
