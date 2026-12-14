import time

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
    assert len(ex) == 11 and {"id", "title", "request_text"} <= set(ex[0])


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
