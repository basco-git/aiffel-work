"""인사 시스템 웹훅 트리거: 비밀값, 형식 검사, 중복 이벤트, 승인 전 반영 0건."""
from app import config
from tests.fake_llm import s1_script
from tests.test_api import client

EV = {"event_id": "hr-0001", "event_type": "employee.resignation_registered", "employee_id": "E001",
      "resign_date": "2026-12-31", "reason_category": "personal_voluntary", "program_loss_code": "11"}


def test_webhook_off_without_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    c, _ = client(tmp_path, s1_script())
    assert c.post("/api/webhook/offboarding", json=EV).status_code == 503


def test_webhook_secret_and_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "s3cret-test")
    c, _ = client(tmp_path, s1_script())
    assert c.post("/api/webhook/offboarding", json=EV).status_code == 401
    assert c.post("/api/webhook/offboarding", json=EV, headers={"X-Webhook-Secret": "wrong"}).status_code == 401
    h = {"X-Webhook-Secret": "s3cret-test"}
    for bad in ({"employee_id": "E999"}, {"resign_date": "2026/12/31"}, {"reason_category": "x"},
                {"program_loss_code": "99"}, {"event_type": "other"}, {"event_id": "공백 있음"}):
        r = c.post("/api/webhook/offboarding", json=dict(EV, **bad), headers=h)
        assert r.status_code == 400 and r.json()["detail"], bad


def test_webhook_starts_run_once_and_waits_for_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "s3cret-test")
    c, _ = client(tmp_path, s1_script())
    h = {"X-Webhook-Secret": "s3cret-test"}
    r = c.post("/api/webhook/offboarding", json=EV, headers=h).json()
    assert r["duplicate"] is False and "웹훅" in r["request_text"] and "코드 11" in r["request_text"]
    d = c.get(f"/api/runs/{r['run_id']}").json()
    # 시작은 자동이지만 반영은 사람 승인 전까지 하지 않는다
    assert d["run"]["status"] == "waiting_approval" and d["run"]["trigger"] == "webhook"
    assert c.get("/api/hr/E001").json()["재직상태"] == "재직"
    # 인사 시스템이 같은 이벤트를 다시 보내도 새 실행을 만들지 않는다
    r2 = c.post("/api/webhook/offboarding", json=EV, headers=h).json()
    assert r2 == {"run_id": r["run_id"], "duplicate": True}
    lst = c.get("/api/runs").json()
    assert len(lst) == 1 and lst[0]["trigger"] == "webhook"


def test_webhook_demo(tmp_path, monkeypatch):
    c, _ = client(tmp_path, s1_script(emp="E006"))
    r = c.post("/api/webhook/demo").json()
    assert r["employee_id"] == "E006" and r["duplicate"] is False
    assert c.get("/api/runs").json()[0]["trigger"] == "webhook-demo"
    monkeypatch.setattr(config, "WEBHOOK_DEMO_ENABLED", False)
    assert c.post("/api/webhook/demo").status_code == 403
