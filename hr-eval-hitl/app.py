"""
HR 인사평가 HITL 웹 데모 서버 — FastAPI + LangGraph(SqliteSaver)
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from datetime import date
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import agent

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"

load_dotenv(BASE_DIR / ".env")

EXTERNAL_DAILY_EVAL_LIMIT = int(os.getenv("EXTERNAL_DAILY_EVAL_LIMIT", "15"))

app = FastAPI(title="PayFlow HR 인사평가 HITL 에이전트", version="1.1.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def init_usage_table():
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS external_usage (
            usage_date TEXT PRIMARY KEY,
            eval_count INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


init_usage_table()


def is_local_request(request: Request) -> bool:
    """로컬 접속(무제한) vs 외부 접속(터널·배포, 일일 횟수 제한) 판별."""
    if request.headers.get("x-forwarded-for") or request.headers.get("x-forwarded-host"):
        return False
    host = (request.headers.get("host") or "").split(":")[0].lower()
    client_ip = (request.client.host if request.client else "").lower()
    return host in ("127.0.0.1", "localhost", "::1") and client_ip in ("127.0.0.1", "::1", "localhost")


def get_external_usage_today() -> int:
    today = date.today().isoformat()
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    row = conn.execute("SELECT eval_count FROM external_usage WHERE usage_date = ?", (today,)).fetchone()
    conn.close()
    return int(row[0]) if row else 0


def increment_external_usage(delta: int):
    if delta <= 0:
        return
    today = date.today().isoformat()
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    conn.execute(
        """
        INSERT INTO external_usage (usage_date, eval_count) VALUES (?, ?)
        ON CONFLICT(usage_date) DO UPDATE SET eval_count = eval_count + excluded.eval_count
        """,
        (today, delta),
    )
    conn.commit()
    conn.close()


def load_employees() -> list[dict]:
    with (DATA_DIR / "employees.json").open(encoding="utf-8") as f:
        return json.load(f)


class BatchEvalRequest(BaseModel):
    emp_ids: list[str]
    provider: Optional[str] = None


class DecisionRequest(BaseModel):
    action: str  # approve | modify_approve | re_evaluate | reject
    actor_role: str = "ceo_or_comp_approver"  # ceo_or_comp_approver | evaluator_1st_2nd
    actor_name: str = "대표이사 (연봉결정권자)"
    target_grade: Optional[str] = None
    reason: str = ""


@app.get("/")
def index():
    return FileResponse(
        str(STATIC_DIR / "index.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "payflow-hr-hitl"}


@app.get("/api/config")
def get_config(request: Request):
    employees = load_employees()
    org_tree: dict[str, list[str]] = {}
    for e in employees:
        org_tree.setdefault(e["division"], [])
        if e["team"] not in org_tree[e["division"]]:
            org_tree[e["division"]].append(e["team"])
    local = is_local_request(request)
    used_today = get_external_usage_today()
    return {
        "default_provider": os.getenv("LLM_PROVIDER", "anthropic"),
        "anthropic_model": os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001"),
        "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "has_anthropic_key": bool(os.getenv("ANTHROPIC_API_KEY")),
        "has_openai_key": bool(os.getenv("OPENAI_API_KEY")),
        "min_reason_length": agent.MIN_REASON_LENGTH,
        "max_re_eval": agent.MAX_RE_EVAL,
        "recursion_limit": agent.RECURSION_LIMIT,
        "access_mode": "local" if local else "external",
        "external_limit": EXTERNAL_DAILY_EVAL_LIMIT,
        "external_used": used_today,
        "external_remaining": max(0, EXTERNAL_DAILY_EVAL_LIMIT - used_today),
        "org_tree": org_tree,
        "total_employees": len(employees),
    }


@app.get("/api/employees")
def list_employees():
    employees = load_employees()
    enriched = []
    for e in employees:
        m = agent.compute_quantitative_metrics(e)
        enriched.append({
            "emp_id": e["emp_id"],
            "name": e["name"],
            "division": e["division"],
            "team": e["team"],
            "org_type": e["org_type"],
            "role": e["role"],
            "level": e["level"],
            "special_status": e["special_status"],
            "prev_grade": e["prev_grade"],
            "kpi_score": m["kpi_score"],
            "kpi_grade": m["kpi_grade"],
            "eval_1st_grade": e["eval_1st"]["suggested_grade"],
            "eval_2nd_grade": e["eval_2nd"]["suggested_grade"],
            "peer_count": m["peer_count"],
            "scenario_tag": e["scenario_tag"],
            "should_stop": e["should_stop"],
        })
    return {"employees": enriched}


@app.post("/api/evaluate/batch")
def run_batch_evaluation(req: BatchEvalRequest, request: Request):
    employees = {e["emp_id"]: e for e in load_employees()}
    local = is_local_request(request)

    # 이미 실행된 직원 중복 방지
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    existing_ids = {row[0] for row in conn.execute("SELECT DISTINCT emp_id FROM eval_runs").fetchall()}
    conn.close()

    to_run = [eid for eid in req.emp_ids if eid in employees and eid not in existing_ids]
    skipped_count = len([eid for eid in req.emp_ids if eid in existing_ids])

    if not to_run:
        return {
            "count": 0,
            "skipped_count": skipped_count,
            "auto_count": 0,
            "pending_count": 0,
            "results": [],
            "message": f"선택한 {skipped_count}명은 이미 평가가 실행되었습니다. 다시 테스트하려면 [데모 초기화]를 눌러 주세요.",
        }

    # 외부 접속일 때만 일일 횟수 제한 적용 (로컬은 무제한)
    if not local:
        used = get_external_usage_today()
        remaining = max(0, EXTERNAL_DAILY_EVAL_LIMIT - used)
        if remaining <= 0:
            raise HTTPException(
                status_code=429,
                detail=f"외부 접속 일일 AI 평가 한도({EXTERNAL_DAILY_EVAL_LIMIT}건)에 도달했습니다. 기존 대기 건 승인·조작은 계속 가능하며, 로컬 실행 시 무제한으로 평가할 수 있습니다.",
            )
        if len(to_run) > remaining:
            raise HTTPException(
                status_code=429,
                detail=f"외부 접속 잔여 평가 한도가 {remaining}건입니다(요청 {len(to_run)}건). 인원이 적은 팀을 선택하거나 [④ 50인 조직도]에서 개별 실행해 주세요.",
            )

    results = []
    for emp_id in to_run:
        emp = employees[emp_id]
        try:
            res = agent.start_evaluation(emp, provider=req.provider)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"{emp['name']} LLM 평가 중 오류 발생: {exc}")
        if not local:
            increment_external_usage(1)
        results.append({
            "emp_id": emp_id,
            "name": emp["name"],
            "team": emp["team"],
            "thread_id": res["thread_id"],
            "status": res["status"],
            "final_grade": res.get("final_grade", ""),
        })

    used_after = get_external_usage_today()
    return {
        "count": len(results),
        "skipped_count": skipped_count,
        "auto_count": sum(1 for r in results if r["status"] == "auto_finalized"),
        "pending_count": sum(1 for r in results if r["status"] == "pending_review"),
        "external_remaining": None if local else max(0, EXTERNAL_DAILY_EVAL_LIMIT - used_after),
        "results": results,
    }


@app.get("/api/runs")
def list_runs():
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM eval_runs ORDER BY updated_at DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    for r in rows:
        r["reasons"] = json.loads(r.pop("reasons_json", "[]") or "[]")
        # SqliteSaver 실제 체크포인트 next 상태 동기화 확인
        detail = agent.get_thread_detail(r["thread_id"])
        r["checkpoint_active"] = bool(detail and detail["is_pending"])

    counts = {
        "all": len(rows),
        "pending": sum(1 for r in rows if r["status"] == "pending_review"),
        "auto": sum(1 for r in rows if r["status"] == "auto_finalized"),
        "approved": sum(1 for r in rows if r["status"] in ("human_approved", "human_modified")),
        "hold": sum(1 for r in rows if r["status"] == "committee_hold"),
    }
    return {"counts": counts, "runs": rows}


@app.get("/api/runs/{thread_id}")
def get_run_detail(thread_id: str):
    detail = agent.get_thread_detail(thread_id)
    if not detail:
        raise HTTPException(status_code=404, detail="해당 실행 기록(thread_id)을 체크포인터에서 찾을 수 없습니다.")
    return detail


@app.post("/api/runs/{thread_id}/decide")
def decide_run(thread_id: str, req: DecisionRequest, request: Request):
    detail = agent.get_thread_detail(thread_id)
    if not detail:
        raise HTTPException(status_code=404, detail="해당 실행 기록을 찾을 수 없습니다.")
    if not detail["is_pending"]:
        raise HTTPException(status_code=400, detail="이미 확정되거나 종료된 건입니다.")

    local = is_local_request(request)
    # 외부 접속 시 LLM을 호출하는 동작(re_evaluate, modify_approve)도 일일 한도 체크
    if not local and req.action in ("re_evaluate", "modify_approve"):
        used = get_external_usage_today()
        if used >= EXTERNAL_DAILY_EVAL_LIMIT:
            raise HTTPException(
                status_code=429,
                detail=f"외부 접속 일일 LLM 호출 한도({EXTERNAL_DAILY_EVAL_LIMIT}건)에 도달했습니다. 원안 승인·반려는 한도 없이 가능합니다.",
            )

    try:
        res = agent.resume_evaluation(thread_id, req.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"결정 처리 중 오류가 발생했습니다: {exc}")

    if not local and req.action in ("re_evaluate", "modify_approve"):
        increment_external_usage(1)

    updated = agent.get_thread_detail(thread_id)
    return {"result": res, "detail": updated}


@app.get("/api/audit-logs")
def list_audit_logs():
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 200")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"logs": rows}


@app.get("/api/eval-results")
def get_eval_results():
    path = DATA_DIR / "eval_results.json"
    if not path.exists():
        return {"available": False, "data": None}
    with path.open(encoding="utf-8") as f:
        return {"available": True, "data": json.load(f)}


@app.post("/api/reset")
def reset_runtime():
    """데모 초기화: 실행 이력·감사 로그·체크포인터를 초기화한다."""
    conn = sqlite3.connect(agent.HR_STORE_DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM eval_runs")
    cur.execute("DELETE FROM audit_logs")
    conn.commit()
    conn.close()

    # SqliteSaver 연결 재초기화
    if agent._SQLITE_CONN is not None:
        try:
            agent._SQLITE_CONN.close()
        except Exception:
            pass
        agent._SQLITE_CONN = None
        agent._COMPILED_APP = None

    for p in (agent.CHECKPOINT_DB_PATH, Path(f"{agent.CHECKPOINT_DB_PATH}-wal"), Path(f"{agent.CHECKPOINT_DB_PATH}-shm")):
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass

    agent.get_compiled_app()
    return {"ok": True}
