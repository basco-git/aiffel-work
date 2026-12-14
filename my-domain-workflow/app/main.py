"""FastAPI 진입점. API 약속(docs/api-contract.md)의 엔드포인트와 정적 화면(app/static)을 제공한다."""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, llm as llm_mod
from .agent import Agent, RunError
from .store import Store
from .rules_table import build_rules
from . import webhook
from .tools import documents, hr_data, registry as R

STATIC = Path(__file__).resolve().parent / "static"


class RunBody(BaseModel):
    request_text: str
    ref_date: str | None = None
    settings: dict | None = None


class EmployeeValues(BaseModel):
    values: dict


class NewEmployee(BaseModel):
    employee_id: str
    values: dict | None = None


class AnswerBody(BaseModel):
    answer: str


class ApproveBody(BaseModel):
    decision: str
    edits: dict | None = None
    comment: str | None = None


def create_app(store: Store | None = None, client_factory=None, sync: bool = False,
               runs_dir: Path | None = None) -> FastAPI:
    """sync=True면 백그라운드 대신 요청 안에서 루프를 돌린다(시험용)."""
    store = store or Store()
    agent = Agent(store, R.Registry(store, runs_dir), client_factory)
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_):
        _recover()
        yield

    app = FastAPI(title="퇴사 처리 에이전트", lifespan=lifespan)
    app.state.store, app.state.agent = store, agent

    def _recover():
        """서버가 켜질 때만: 꺼지기 전 running이던 실행(루프가 끊김)은 paused로 바꿔 이어하기가 되게 한다."""
        for rid in store.runs_with_status("running") + store.runs_with_status("applying"):
            store.update_run(rid, status="paused", error="서버가 재시작되어 중단되었습니다. [이어하기]로 계속할 수 있습니다.")

    def spawn(run_id: str):
        if sync:
            agent.run_loop(run_id)
        else:
            threading.Thread(target=_guard, args=(run_id,), daemon=True).start()

    def _guard(run_id: str):
        try:
            agent.run_loop(run_id)
        except Exception as e:  # 예상 밖 오류도 상태에 남긴다(키는 메시지에 없음)
            store.update_run(run_id, status="failed", error=f"내부 오류: {type(e).__name__}")

    @app.exception_handler(RunError)
    async def _run_error(_, e: RunError):
        return JSONResponse({"detail": e.detail}, status_code=e.code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_, e: RequestValidationError):
        return JSONResponse({"detail": "요청 형식이 올바르지 않습니다."}, status_code=422)

    @app.get("/api/health")
    def health():
        s = llm_mod.resolve_settings(None)
        return {"ok": True, "provider": s["provider"], "model": s["model"]}

    @app.get("/api/examples")
    def examples():
        try:
            data = json.loads(config.SCENARIOS_PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        return [{"id": s["id"], "title": f"{s['id']} {s['title']}", "request_text": s["request_text"]}
                for s in data["scenarios"]]

    @app.post("/api/runs")
    def create_run(body: RunBody):
        if not body.request_text.strip():
            raise HTTPException(400, "요청문을 입력해 주세요.")
        st = body.settings or {}
        if st.get("provider") not in (None, "", "gemini", "vllm", "custom"):
            raise HTTPException(400, "provider는 gemini, vllm, custom 중 하나여야 합니다.")
        if st.get("base_url"):
            bad = llm_mod.validate_base_url(st["base_url"])
            if bad:
                raise HTTPException(400, bad)
        if st.get("tool_desc") not in (None, "", "short", "long"):
            raise HTTPException(400, "tool_desc는 short 또는 long이어야 합니다.")
        ref = body.ref_date or config.default_ref_date()
        try:
            date.fromisoformat(ref)
        except ValueError:
            raise HTTPException(400, "ref_date는 YYYY-MM-DD 형식이어야 합니다.")
        _check_daily_limit()
        run_id = agent.create_run(body.request_text, ref, st)
        spawn(run_id)
        return {"run_id": run_id}

    def _check_daily_limit():
        if store.count_runs_on(date.today().isoformat()) >= config.MAX_RUNS_PER_DAY:
            raise HTTPException(429, f"하루 실행 한도({config.MAX_RUNS_PER_DAY}건)를 넘었습니다. 내일 다시 시도해 주세요.")

    def _start_from_event(ev: dict, source: str):
        """웹훅 이벤트로 실행을 시작한다. 같은 event_id는 한 번만 실행한다(인사 시스템 재전송 대비)."""
        try:
            emp, text = webhook.validate_event(ev, store)
        except ValueError as e:
            raise HTTPException(400, str(e))
        old = store.webhook_run(ev["event_id"])
        if old:
            return {"run_id": old, "duplicate": True}
        _check_daily_limit()
        run_id = agent.create_run(text, config.default_ref_date(), {})
        store.add_webhook_event(ev["event_id"], run_id, source)
        spawn(run_id)
        return {"run_id": run_id, "duplicate": False, "employee_id": emp["employee_id"], "request_text": text}

    @app.post("/api/webhook/offboarding")
    def webhook_offboarding(ev: dict, x_webhook_secret: str | None = Header(default=None)):
        if not config.WEBHOOK_SECRET:
            raise HTTPException(503, "웹훅이 꺼져 있습니다(WEBHOOK_SECRET 미설정).")
        if not webhook.secret_ok(config.WEBHOOK_SECRET, x_webhook_secret):
            raise HTTPException(401, "웹훅 비밀값이 맞지 않습니다.")
        return _start_from_event(ev, "webhook")

    @app.post("/api/webhook/demo")
    def webhook_demo():
        """공개 시연: 서버가 가상 인사 시스템이 되어 퇴사 등록 이벤트 하나를 보낸다(비밀값 없이, 고정 내용)."""
        if not config.WEBHOOK_DEMO_ENABLED:
            raise HTTPException(403, "웹훅 시연이 꺼져 있습니다.")
        ev = dict(webhook.DEMO_EVENT, event_id="demo-" + uuid.uuid4().hex[:10])
        return _start_from_event(ev, "webhook-demo")

    @app.get("/api/runs")
    def list_runs():
        return [{"run_id": r["run_id"], "created_at": r["created_at"], "status": r["status"], "title": r["title"],
                 "duration_ms": r["duration_ms"], "tokens": r["tokens_in"] + r["tokens_out"],
                 "cost_usd": r["cost_usd"], "llm_calls": r["llm_calls"], "trigger": r["trigger"] or "manual"}
                for r in store.list_runs()]

    def _need(run_id):
        r = store.get_run(run_id)
        if not r:
            raise HTTPException(404, "실행을 찾을 수 없습니다.")
        return r

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str):
        r = _need(run_id)
        steps = store.get_steps(run_id)
        st = r["state"] or {}
        s = r["settings"]
        return {
            "run": {"run_id": run_id, "status": r["status"], "request_text": r["request_text"],
                    "ref_date": r["ref_date"], "employee_id": r["employee_id"], "trigger": store.trigger_of(run_id) or "manual",
                    "settings": {k: s.get(k) for k in ("provider", "model", "tool_desc", "review")},
                    "created_at": r["created_at"], "duration_ms": r["duration_ms"],
                    "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"], "cost_usd": r["cost_usd"],
                    "cost_note": "단가 미설정" if not r["cost_usd"] and r["llm_calls"] else "",
                    "llm_calls": r["llm_calls"], "error": r["error"]},
            "steps": steps,
            "pending": r["pending"],
            "documents": st.get("documents", []),
            "warnings": st.get("warnings", []),
        }

    @app.post("/api/runs/{run_id}/answer")
    def answer(run_id: str, body: AnswerBody):
        _need(run_id)
        if agent.answer(run_id, body.answer):
            spawn(run_id)
        return {"ok": True}

    @app.post("/api/runs/{run_id}/approve")
    def approve(run_id: str, body: ApproveBody):
        _need(run_id)
        agent.approve(run_id, body.decision, body.edits, body.comment)
        return {"ok": True}

    @app.post("/api/runs/{run_id}/resume")
    def resume(run_id: str):
        _need(run_id)
        agent.resume(run_id)
        spawn(run_id)
        return {"ok": True}

    @app.get("/api/runs/{run_id}/files/{name}")
    def get_file(run_id: str, name: str):
        _need(run_id)
        if name not in documents.DOC_TITLES:  # 허용 목록만(경로 조작 방지)
            raise HTTPException(404, "파일을 찾을 수 없습니다.")
        p = agent.reg.runs_dir / run_id / name
        if not p.exists():
            raise HTTPException(404, "파일을 찾을 수 없습니다.")
        return FileResponse(p, media_type="text/markdown; charset=utf-8")

    def _demo_enabled():
        if os.getenv("DEMO_RESET_ENABLED", "1") == "0":
            raise HTTPException(403, "데모 기능이 꺼져 있어 데이터를 바꿀 수 없습니다.")

    @app.post("/api/demo/reset")
    def demo_reset():
        if os.getenv("DEMO_RESET_ENABLED", "1") == "0":
            raise HTTPException(403, "데모 초기화가 꺼져 있습니다.")
        return {"ok": True, "cleared": store.clear_hr_changes(), "cleared_overrides": store.clear_overrides()}

    # ---- 「원본 데이터」: 원본 data/employees.json은 고치지 않고 SQLite 덧씌우기에 저장한다(삭제 API 없음)
    @app.get("/api/data/schema")
    def data_schema():
        return {"id_field": hr_data.ID_FIELD, "fields": hr_data.FIELDS}

    @app.get("/api/data/employees")
    def data_employees():
        return hr_data.list_rows(store)

    @app.put("/api/data/employees/{employee_id}")
    def data_update(employee_id: str, body: EmployeeValues):
        _demo_enabled()
        try:
            return hr_data.update_employee(store, employee_id, body.values)
        except KeyError:
            raise HTTPException(404, "직원을 찾을 수 없습니다.")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/data/employees")
    def data_add(body: NewEmployee):
        _demo_enabled()
        try:
            return hr_data.add_employee(store, body.employee_id, body.values or {})
        except FileExistsError:
            raise HTTPException(409, "이미 있는 사번입니다.")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/data/rules")
    def data_rules():
        return build_rules()

    @app.get("/api/hr/{employee_id}")
    def hr(employee_id: str):
        v = hr_data.current_view(store, employee_id)
        if v is None:
            raise HTTPException(404, "직원을 찾을 수 없습니다.")
        return v

    if STATIC.exists():
        app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app


_app = None


def __getattr__(name):
    """모듈 수준 app은 처음 접근할 때 만든다(import만으로 DB를 열지 않음). uvicorn app.main:app 지원."""
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)
