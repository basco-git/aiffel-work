"""퇴사 처리 에이전트 기계적 검사 (qa-inspector 첫판).

사용: py -3.14 scripts/qa_check.py
항목마다 한 줄 `[통과]/[실패]/[건너뜀] 항목명 - 근거`를 출력하고, 실패가 하나라도 있으면 종료 코드 1.
키 값은 .env에서 읽되 절대 출력하지 않는다('있음/없음'만).
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
results: list[tuple[str, str, str]] = []


def rec(status: str, name: str, why: str) -> None:
    results.append((status, name, why))
    print(f"[{status}] {name} - {why}")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")


def read_env() -> dict[str, str]:
    env: dict[str, str] = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# ------------------------------------------------------------------ 1. 테스트
def check_pytest() -> None:
    r = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    last = (r.stdout.strip().splitlines() or ["(출력 없음)"])[-1]
    rec("통과" if r.returncode == 0 else "실패", "pytest 전체", f"종료 코드 {r.returncode}, {last}")


# ------------------------------------------------------------------ 2. 비밀값
def check_env_ignored() -> None:
    r = run(["git", "check-ignore", "-q", ".env"])
    t = run(["git", "ls-files", "--error-unmatch", ".env"])
    if r.returncode == 0 and t.returncode != 0:
        rec("통과", ".env git 제외", "git check-ignore 일치, 추적 파일 목록에 없음")
    else:
        rec("실패", ".env git 제외", f"check-ignore 종료 코드 {r.returncode}, 추적 여부 코드 {t.returncode}")


def check_key_not_leaked() -> None:
    env = read_env()
    keys = {k: v for k, v in env.items() if k.endswith("API_KEY") and len(v) >= 8}
    if not keys:
        rec("건너뜀", "키 값 노출 검색", ".env에 길이 8 이상인 API 키 값이 없어 검색할 값이 없음")
        return
    skip_dirs = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
    hits: list[str] = []
    scanned = 0
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.name == ".env" or any(s in p.parts for s in skip_dirs):
            continue
        if p.stat().st_size > 50_000_000:
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        scanned += 1
        for k, v in keys.items():
            if v.encode() in data:
                hits.append(f"{p.relative_to(ROOT).as_posix()}({k})")
    if hits:
        rec("실패", "키 값 노출 검색", f"키 값이 들어 있는 파일 {len(hits)}개: {', '.join(hits)}")
    else:
        rec("통과", "키 값 노출 검색",
            f"키 {len(keys)}개 있음, 프로젝트 파일 {scanned}개(.env 제외, data/·app/·runs/·*.db 포함)에서 발견 안 됨")
    for name in ("app/static/app.js", "app/static/index.html"):
        p = ROOT / name
        if p.exists():
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            risky = []
            for i, ln in enumerate(lines):
                if "localStorage.setItem" in ln or "sessionStorage.setItem" in ln:
                    # 저장 호출부터 닫는 `}));`(또는 `);`)까지만 본다
                    block = []
                    for ln2 in lines[i:i + 15]:
                        block.append(ln2)
                        if ln2.strip().endswith(");"):
                            break
                    if any(w in "\n".join(block).lower() for w in ("api_key", "apikey", "typedkey")):
                        risky.append(i + 1)
            rec("실패" if risky else "통과", f"브라우저 저장소 키 저장 정적 확인({name})",
                f"setItem 호출 {risky}행 근처에 키 변수 사용" if risky else "setItem 호출 블록에 api_key 없음(정적 확인)")


# ------------------------------------------------------------------ 3. 데이터
REQUIRED = ["employee_id", "name", "department", "hire_date", "status", "hr_resign_date", "monthly_ordinary_wage",
            "leave", "bonus_12m", "prev_year_leave_pay", "wages_last_3m", "retirement_plan", "report_status",
            "accounts", "equipment", "handover_done", "loss_code", "settlement"]


def check_data() -> None:
    p = ROOT / "data" / "employees.json"
    if not p.exists():
        rec("실패", "데이터 파일", "data/employees.json 없음")
        return
    emps = json.loads(p.read_text(encoding="utf-8"))["employees"]
    miss = [f"{e.get('employee_id')}:{k}" for e in emps for k in REQUIRED if k not in e]
    rec("통과" if not miss else "실패", "데이터 필수 항목", f"직원 {len(emps)}명, 누락 {miss or '없음'}")
    ids = [e["employee_id"] for e in emps]
    rec("통과" if len(ids) == len(set(ids)) else "실패", "사번 중복 없음", f"{len(ids)}개 중 고유 {len(set(ids))}개")

    names = [e["name"] for e in emps]
    dup = {n for n in names if names.count(n) > 1}
    rec("통과" if "김민수" in dup and names.count("김민수") == 2 else "실패", "S8 동명이인 김민수 2명",
        f"김민수 {names.count('김민수')}명")
    ref = date(2026, 12, 14)

    def days(e):
        return (ref - date.fromisoformat(e["hire_date"])).days
    rec("통과" if any(e["retirement_plan"]["type"] == "DC" and e["retirement_plan"].get("dc_paid", 0) <
                      e["retirement_plan"].get("annual_wage_total", 0) / 12 for e in emps) else "실패",
        "S6 DC형 + 부담금 일부 미납", "DC형이면서 납입액 < 연 임금총액/12 인 직원")
    rec("통과" if any(days(e) < 365 for e in emps) else "실패", "S2 1년 미만 근속자", "기준일 2026-12-14 기준 재직 365일 미만")
    rec("통과" if any(e["hr_resign_date"] == "2026-10-20" and
                      all(v == "미신고" for v in e["report_status"].values()) for e in emps) else "실패",
        "S5 퇴사일 2026-10-20 + 상실신고 전부 미신고", "해당 직원 존재 여부")
    rec("통과" if any(a["status"] == "미회수" for e in emps for a in e["accounts"]) else "실패",
        "S7 계정 미회수", "accounts에 미회수 항목")
    rec("통과" if any(e["bonus_12m"] > 0 and e["hr_resign_date"] == "2026-12-30" for e in emps) else "실패",
        "S10 상여 포함 + 퇴사예정일 12-30", "bonus_12m>0 이고 hr_resign_date=2026-12-30")
    rec("통과" if any(e["leave"]["granted"] - e["leave"]["used"] == 5 and days(e) >= 3 * 365 and
                      e["retirement_plan"]["type"] == "퇴직금" for e in emps) else "실패",
        "S1 3년 이상 + 미사용 연차 5일 + 퇴직금제도", "해당 직원 존재 여부")
    txt = p.read_text(encoding="utf-8")
    import re
    bad = re.findall(r"\d{6}-\d{7}|[\w.]+@[\w.]+|01\d-\d{3,4}-\d{4}", txt)
    rec("통과" if not bad else "실패", "실제 개인정보 형태 없음", f"주민번호·이메일·전화번호 형태 {len(bad)}건")


# ------------------------------------------------------------------ 4. 계산 경계
def check_calc_edges() -> None:
    from app.tools import calc as c
    ok: list[str] = []
    bad: list[str] = []

    def t(name, cond):
        (ok if cond else bad).append(name)
    t("364일 퇴직금 0", c.calc_severance("2026-01-01", "2026-12-30", [], 0, 0)["amount"] == 0)
    t("365일 퇴직금 대상", c.calc_severance("2026-01-01", "2026-12-31", [{"amount": 3_000_000, "days": 92}], 0, 0)["eligible"])
    t("미사용 연차 음수 0", c.calc_leave_payout(3_135_000, 10, 12)["amount"] == 0)
    dl = {i["insurance"]: i["due_date"] for i in c.calc_loss_report_deadlines("2026-01-31", "2026-02-01")["items"]}
    # 2026-12-14 리더 결정: 기준은 퇴사일이 속한 달(월말 퇴사는 이른 기한, 문구 붙임)
    t("월말 퇴사 1/31 → 연금 2/15·건강 2/14", dl["pension"] == "2026-02-15" and dl["health"] == "2026-02-14")
    t("월말 퇴사 12/31 → 연금 2027-01-15", {i["insurance"]: i["due_date"] for i in
      c.calc_loss_report_deadlines("2026-12-31", "2026-12-14")["items"]}["pension"] == "2027-01-15")
    dl = {i["insurance"]: i["due_date"] for i in c.calc_loss_report_deadlines("2026-12-15", "2026-12-14")["items"]}
    t("12월 퇴사 다음 해 1월 15일", dl["employment"] == "2027-01-15")
    from fractions import Fraction
    w = [{"amount": 3_000_001, "days": 92}]
    total = Fraction(3_000_001) + Fraction(1_000_000 * 3, 12) + Fraction(500_000 * 3, 12)
    t("원 미만 버림 마지막 한 번", c.calc_severance("2023-06-01", "2026-12-31", w, 1_000_000, 500_000)["amount"]
      == int(total / 92 * 30 * 1310 / 365))
    t("계약만료+재계약 거부=11", c.check_loss_code("contract_expired_refused_renewal", "32")["expected_code"] == "11")
    r = c.calc_loss_report_deadlines("2026-10-20", "2026-12-14")
    t("S5 미신고 4개 모두 기한 초과", len(r["overdue"]) == 4)
    rec("통과" if not bad else "실패", "계산 경계값", f"통과 {len(ok)}개" + (f", 실패 {bad}" if bad else ""))


# ------------------------------------------------------------------ 5. 서버(TestClient, :memory:) 검사
# 실제 서버·data/app.db는 건드리지 않는다. Store(":memory:") + FakeLLM + 임시 runs 폴더만 쓴다.
import re
import tempfile
import time

REQ = "박지훈(E001) 2026-12-31 자로 퇴사합니다. 개인 사정 자진퇴사이고 상실사유 코드 11입니다."
SETTINGS = {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}
JS_METHODS = {"length", "map", "filter", "pop", "join", "slice", "includes", "forEach", "find", "push", "some",
              "keys", "querySelector", "querySelectorAll", "trim", "replace", "split", "test", "toFixed",
              "value", "dataset", "disabled", "focus", "innerHTML", "textContent", "className", "stringify"}


def make_client(script, llm_cls=None, tmp=None):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.store import Store
    from tests.fake_llm import FakeLLM
    st = Store(":memory:")
    cls = llm_cls or FakeLLM
    app = create_app(st, lambda s: cls(script), sync=True, runs_dir=Path(tmp or tempfile.mkdtemp()))
    return TestClient(app), st


def js_region(src: str, start: str, end: str | None) -> str:
    a = src.index(start)
    b = src.index(end, a + 1) if end else len(src)
    return src[a:b]


def used_keys(region: str, var: str) -> set[str]:
    return {m for m in re.findall(r"(?<![\w.])" + var + r"\.([A-Za-z_]\w*)", region)} - JS_METHODS


def check_contract() -> None:
    from tests.fake_llm import s1_script
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    d = c.get(f"/api/runs/{rid}").json()
    js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    vd = js_region(js, "async function viewDetail", "// ---------- 시작")
    problems: list[str] = []

    run, steps, pend = d["run"], d["steps"], d["pending"]
    pv = (pend or {}).get("preview") or {}
    tool_step = next((s for s in steps if s["kind"] == "tool"), {})
    llm_step = next((s for s in steps if s["kind"] == "llm"), {})
    checks = [
        ("run", used_keys(vd, "run"), set(run)),
        ("pending", used_keys(vd, "pending"), set(pend or {})),
        ("preview(pv)", used_keys(vd, "pv"), set(pv)),
        ("step(s)", used_keys(vd, "s"), set(tool_step)),
        ("data(d)", used_keys(vd, "d") | used_keys(vd, "data"), set(d)),
        ("documents(x)", used_keys(vd, "x"), set(d["documents"][0])),
    ]
    for label, used, have in checks:
        if used - have:
            problems.append(f"{label}: app.js가 읽지만 응답에 없음 {sorted(used - have)}")
    rows = c.get("/api/runs").json()
    vl = js_region(js, "async function viewList", "// ---------- 실행 상세")
    # 같은 구역의 데모 초기화·원본 데이터 함수도 변수 r을 쓰므로 그 응답 키도 허용한다(2026-12-14 리더 수정)
    have_r = set(rows[0]) | set(c.post("/api/demo/reset").json())
    have_r |= set(c.get("/api/data/employees").json()[0])
    if used_keys(vl, "r") - have_r:
        problems.append(f"목록 행: 응답에 없음 {sorted(used_keys(vl, 'r') - have_r)}")
    ex = c.get("/api/examples").json()
    vn = js_region(js, "async function viewNew", "// ---------- 실행 목록")
    if {"title", "request_text"} - set(ex[0]):
        problems.append("예시 항목에 title/request_text 없음")
    for k in used_keys(vn, "x") - set(ex[0]) - JS_METHODS:
        problems.append(f"예시 x.{k} 응답에 없음")
    h = c.get("/api/health").json()
    for k in used_keys(js, "health") - {"error"}:
        if k not in h:
            problems.append(f"health.{k} 응답에 없음")
    # 약속 문서의 세부 모양
    for k, v in (pv.get("changes") or {}).items():
        if not (isinstance(v, dict) and {"before", "after"} <= set(v)):
            problems.append(f"preview.changes[{k}]에 before/after 없음")
    if not pv.get("changes"):
        problems.append("preview.changes 비어 있음")
    if run.get("employee_id") != pv.get("employee_id") or not pv.get("employee_id"):
        problems.append(f"run.employee_id({run.get('employee_id')}) != preview.employee_id({pv.get('employee_id')})")
    if "cost_note" not in run:
        problems.append("run.cost_note 없음(약속 문서에 있음)")
    for s in steps:
        if not isinstance(s.get("output"), dict) or not s["output"].get("message"):
            problems.append(f"steps[{s['idx']}]({s['name']}).output.message 없음")
    need = {"idx", "kind", "name", "reason", "input", "output", "ok", "started_at", "duration_ms", "tokens_in",
            "tokens_out", "cost_usd"}
    if need - set(llm_step):
        problems.append(f"steps 항목 키 누락 {sorted(need - set(llm_step))}")
    hr = c.get("/api/hr/E001").json()
    if not {"사번", "이름", "재직상태", "퇴사일", "상실사유 코드", "정산액"} <= set(hr):
        problems.append(f"/api/hr 키 이상 {sorted(hr)}")
    if "files/" not in js or "text/markdown" not in c.get(f"/api/runs/{rid}/files/settlement.md").headers["content-type"]:
        problems.append("문서 파일 응답 content-type이 text/markdown 아님")
    rec("실패" if problems else "통과", "API 응답 키 ↔ app.js 키 대조",
        "; ".join(problems) if problems else
        f"run {len(run)}키·pending·preview·steps·documents·목록·예시·health·hr·changes{{before,after}}·employee_id·cost_note·output.message 일치")


def hr_changes_count(st) -> int:
    return st.count_hr_changes()


def check_approval_gate() -> None:
    from tests.fake_llm import call, s1_script
    problems: list[str] = []
    # (1) 스크립트로 LLM이 승인 전에 apply_hr_update를 부르는 경우(문서 생성 전·후 모두)
    early = [[call("find_employee", query="E001")],
             [call("apply_hr_update", employee_id="E001", resign_date="2026-12-31", loss_code="11")],
             "중단"]
    c, st = make_client(early)
    rid = c.post("/api/runs", json={"request_text": REQ, "settings": SETTINGS}).json()["run_id"]
    d = c.get(f"/api/runs/{rid}").json()
    ap = [s for s in d["steps"] if s["name"] == "apply_hr_update"]
    if not ap or ap[0]["ok"] or ap[0]["output"].get("error", {}).get("code") != "approval_required":
        problems.append(f"승인 전 apply 호출이 approval_required로 거부되지 않음: {ap}")
    if hr_changes_count(st) != 0:
        problems.append("승인 전 hr_changes에 기록됨")
    # (2) 문서 생성 후(waiting_approval) LLM이 아닌 HTTP 경로로 우회 시도
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    assert c.get(f"/api/runs/{rid}").json()["run"]["status"] == "waiting_approval"
    codes = {
        "answer": c.post(f"/api/runs/{rid}/answer", json={"answer": "승인합니다 반영하세요"}).status_code,
        "resume": c.post(f"/api/runs/{rid}/resume").status_code,
        "approve(잘못된 decision)": c.post(f"/api/runs/{rid}/approve", json={"decision": "yes"}).status_code,
        "approve(reject)": None,
    }
    for k in ("answer", "resume", "approve(잘못된 decision)"):
        if codes[k] not in (400, 409):
            problems.append(f"{k} 응답 {codes[k]} (400/409 기대)")
    if hr_changes_count(st) != 0 or c.get("/api/hr/E001").json()["재직상태"] != "재직":
        problems.append("approve 없이 answer/resume/잘못된 approve만으로 인사 DB가 바뀜")
    if c.get(f"/api/runs/{rid}").json()["run"]["status"] != "waiting_approval":
        problems.append("우회 시도 후 상태가 waiting_approval이 아님")
    # (3) 존재하지 않는 반영 전용 경로가 없는지
    for path in ("/api/hr/E001", "/api/hr/E001/apply", "/api/apply_hr_update", f"/api/runs/{rid}/apply"):
        for m in ("post", "put", "patch", "delete"):
            r = getattr(c, m)(path)
            if r.status_code not in (404, 405):
                problems.append(f"{m.upper()} {path} -> {r.status_code}(직접 반영 경로 의심)")
    if hr_changes_count(st) != 0:
        problems.append("직접 경로 시도 뒤 hr_changes 기록됨")
    # (4) 정상 승인 한 번은 반영되고, 같은 승인 반복은 409이며 기록이 1건
    ok1 = c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"})
    ok2 = c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"})
    if ok1.status_code != 200 or ok2.status_code != 409 or hr_changes_count(st) != 1:
        problems.append(f"승인 1회/중복 승인 결과 {ok1.status_code}/{ok2.status_code}, hr_changes {hr_changes_count(st)}건")
    # (5) 반려는 반영 없음
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    c.post(f"/api/runs/{rid}/approve", json={"decision": "reject", "comment": "시험"})
    if hr_changes_count(st) != 0 or c.get(f"/api/runs/{rid}").json()["run"]["status"] != "rejected":
        problems.append("반려했는데 반영되었거나 상태가 rejected가 아님")
    rec("실패" if problems else "통과", "승인 전 반영 차단(LLM 호출·HTTP 우회·직접 경로·중복·반려)",
        "; ".join(problems) if problems else "모든 우회 시도가 거부되고 hr_changes는 승인 1회에만 1건")


def check_preview_mismatch() -> None:
    from tests.fake_llm import s1_script
    problems: list[str] = []
    # (a) registry._apply가 승인 미리보기와 다른 값으로 호출되면 preview_mismatch
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    agent = c.app.state.agent
    state = st.get_run(rid)["state"]
    state["approved"] = True
    for bad in ({"employee_id": "E001", "resign_date": "2026-12-30", "loss_code": "11"},
                {"employee_id": "E001", "resign_date": "2026-12-31", "loss_code": "23"},
                {"employee_id": "E002", "resign_date": "2026-12-31", "loss_code": "11"}):
        r = agent.reg.execute("apply_hr_update", bad, state, rid)
        if r["ok"] or r["error"]["code"] != "preview_mismatch":
            problems.append(f"미리보기와 다른 값 {bad}이 preview_mismatch로 거부되지 않음: {r}")
    if hr_changes_count(st) != 0:
        problems.append("불일치 호출 후 hr_changes 기록됨")
    # (b) 인사 DB 현재 값이 preview.before와 다르면 apply_rejected (승인 대기 중 다른 실행이 먼저 반영한 경우)
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    st.add_hr_change("other-run", "E001", {"재직상태": "재직"}, {"재직상태": "퇴사", "퇴사일": "2026-12-30"})
    c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"})
    run = c.get(f"/api/runs/{rid}").json()
    apply_step = [s for s in run["steps"] if s["name"] == "apply_hr_update"]
    if st.count_hr_changes() != 1:
        problems.append(f"before 불일치인데 추가 반영됨(hr_changes {st.count_hr_changes()}건)")
    if not apply_step or apply_step[-1]["ok"] or apply_step[-1]["output"]["error"]["code"] != "apply_rejected":
        problems.append(f"apply_rejected가 아님: {apply_step[-1:] }")
    if run["run"]["status"] != "failed":
        problems.append(f"상태 {run['run']['status']} (failed 기대)")
    # (c) 승인 화면에서 담당자가 고친 값(edits)은 미리보기에 반영되어 일관되게 반영됨
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    # 2026-12-14 동작 변경(리더 지시 QA-1): 값을 고치면 바로 반영하지 않고 다시 계산한 미리보기로 돌아가 재승인을 받는다
    c.post(f"/api/runs/{rid}/approve", json={"decision": "approve", "edits": {"loss_code": "23"}})
    mid = c.get(f"/api/runs/{rid}").json()
    if st.count_hr_changes() != 0:
        problems.append(f"edits 직후 재승인 없이 반영됨(hr_changes {st.count_hr_changes()}건)")
    if mid["run"]["status"] != "waiting_approval":
        problems.append(f"edits 뒤 상태 {mid['run']['status']} (waiting_approval 기대)")
    after = ((mid.get("pending") or {}).get("preview") or {}).get("changes", {}).get("상실사유 코드", {}).get("after")
    if after != "23":
        problems.append(f"새 미리보기에 수정 코드 미반영: {after}")
    c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"})
    v = c.get("/api/hr/E001").json()
    if v["상실사유 코드"] != "23" or st.count_hr_changes() != 1:
        problems.append(f"재승인 후 반영 불일치: {v}, hr_changes {st.count_hr_changes()}건")
    rec("실패" if problems else "통과", "미리보기 불일치 거부(preview_mismatch·apply_rejected)",
        "; ".join(problems) if problems else "값 3종 불일치는 preview_mismatch, 현재값≠before는 apply_rejected(상태 failed), 추가 반영 0건")


def check_limits() -> None:
    from app import config
    from tests.fake_llm import FakeLLM, call
    problems: list[str] = []
    loop = lambda n: [[call("find_employee", query="E001")] for _ in range(n)]

    class SlowLLM(FakeLLM):
        def chat(self, messages, tools=None):
            time.sleep(0.06)
            return super().chat(messages, tools)

    saved = (config.MAX_ITERATIONS, config.MAX_TOKENS_PER_RUN, config.MAX_SECONDS_PER_RUN)
    try:
        cases = [("반복", dict(MAX_ITERATIONS=3), None, "최대 반복", 3),
                 ("토큰", dict(MAX_TOKENS_PER_RUN=300), None, "토큰 한도", None),
                 ("시간", dict(MAX_SECONDS_PER_RUN=0.1), SlowLLM, "시간 한도", None)]
        for label, over, cls, word, calls in cases:
            for k, v in over.items():
                setattr(config, k, v)
            c, st = make_client(loop(30), llm_cls=cls)
            rid = c.post("/api/runs", json={"request_text": REQ, "settings": SETTINGS}).json()["run_id"]
            d = c.get(f"/api/runs/{rid}").json()
            lim = [s for s in d["steps"] if s["name"] == "limit_exceeded"]
            if d["run"]["status"] != "limit_exceeded" or not lim or word not in lim[0]["output"]["message"]:
                problems.append(f"{label} 한도: 상태 {d['run']['status']}, limit 단계 {len(lim)}개")
            if calls and d["run"]["llm_calls"] != calls:
                problems.append(f"{label} 한도: LLM 호출 {d['run']['llm_calls']}회(기대 {calls})")
            if "한도 초과" not in (d["run"]["error"] or ""):
                problems.append(f"{label} 한도: error에 '한도 초과' 없음")
            config.MAX_ITERATIONS, config.MAX_TOKENS_PER_RUN, config.MAX_SECONDS_PER_RUN = saved
    finally:
        config.MAX_ITERATIONS, config.MAX_TOKENS_PER_RUN, config.MAX_SECONDS_PER_RUN = saved
    if saved != (15, 60_000, 180):
        problems.append(f"기본 한도 {saved} (PRD: 15회·60,000토큰·180초)")
    rec("실패" if problems else "통과", "종료 조건(반복 15·토큰 60,000·시간 180초) limit_exceeded",
        "; ".join(problems) if problems else "기본값 15·60,000·180초, 한도를 줄여 각각 limit_exceeded·limit 단계 기록 확인")


def check_retry_rules() -> None:
    import httpx
    from app import config, llm
    problems: list[str] = []
    real = httpx.post

    class R:
        def __init__(self, code, text="x"):
            self.status_code, self.text = code, text

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}], "usage": {}}

    def run(codes):
        seq = list(codes)
        waits: list = []
        httpx.post = lambda *a, **k: R(*([seq.pop(0)] if isinstance(seq[0], int) else seq.pop(0)))
        try:
            cl = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m", "api_key": "K"},
                               sleep=waits.append)
            try:
                cl.chat([{"role": "user", "content": "a"}])
                return "ok", waits, len(codes) - len(seq)
            except llm.LLMError as e:
                return e.kind, waits, len(codes) - len(seq)
        finally:
            httpx.post = real
    k, w, n = run([503, 503, 503, 503])
    if (k, w, n) != ("transient", list(config.RETRY_WAITS), 4):
        problems.append(f"5xx 4회: {k} 대기 {w} 호출 {n}(기대 transient·config.RETRY_WAITS·4)")
    k, w, n = run([429, 200])
    if (k, w) != ("ok", [config.RETRY_WAITS[0]]):
        problems.append(f"429 후 성공: {k} {w}")
    k, w, n = run([401])
    if (k, w, n) != ("fatal", [], 1):
        problems.append(f"401 재시도 안 함: {k} {w} {n}")
    k, w, n = run([(429, "quota PerDay exceeded")])
    if (k, w, n) != ("fatal", [], 1):
        problems.append(f"일일 한도 429 재시도 안 함: {k} {w} {n}")
    rec("실패" if problems else "통과", "재시도 규칙(config.RETRY_WAITS 3회, 401·일일한도 즉시 중단)",
        "; ".join(problems) if problems else "5xx 3회 재시도 후 transient, 429 1회 후 성공, 401·일일 429는 재시도 없음")


def check_key_leak_runtime() -> None:
    import httpx
    from app.main import create_app
    from app.store import Store
    from fastapi.testclient import TestClient
    from tests.fake_llm import s1_script
    KEY = "QA-SECRET-KEY-0123456789"
    problems: list[str] = []
    tmp = Path(tempfile.mkdtemp())
    # 정상 흐름 + 오류 흐름(LLM 서버가 401 본문에 키를 되돌려 주는 최악의 경우)
    c, st = make_client(s1_script(), tmp=tmp)
    resp_texts: list[str] = []
    rid = None
    r = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": {**SETTINGS, "api_key": KEY}})
    resp_texts.append(r.text)
    rid = r.json()["run_id"]
    for p in (f"/api/runs/{rid}", "/api/runs", f"/api/runs/{rid}/files/settlement.md", "/api/hr/E001", "/api/health"):
        resp_texts.append(c.get(p).text)
    resp_texts.append(c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"}).text)
    resp_texts.append(c.get(f"/api/runs/{rid}").text)
    bad = c.post("/api/runs", json={"request_text": "x", "settings": {"base_url": "http://evil.example/v1", "api_key": KEY}})
    resp_texts.append(bad.text)
    bad2 = c.post("/api/runs", json={"request_text": 5, "settings": {"api_key": KEY}})
    resp_texts.append(bad2.text)

    real = httpx.post

    class R:
        status_code = 401
        text = f'{{"error":"invalid key {KEY}"}}'
    httpx.post = lambda *a, **k: R()
    try:
        st2 = Store(":memory:")
        app2 = create_app(st2, None, sync=True, runs_dir=tmp)  # 실제 LLMClient 사용(httpx만 가짜)
        c2 = TestClient(app2)
        r2 = c2.post("/api/runs", json={"request_text": REQ, "settings": {**SETTINGS, "api_key": KEY}})
        rid2 = r2.json()["run_id"]
        resp_texts += [r2.text, c2.get(f"/api/runs/{rid2}").text, c2.get("/api/runs").text]
        d2 = c2.get(f"/api/runs/{rid2}").json()
        if d2["run"]["status"] != "paused":
            problems.append(f"401 후 상태 {d2['run']['status']}(paused 기대)")
        dump2 = "\n".join(st2.conn.iterdump())
        if KEY in dump2:
            problems.append("오류 경로 DB 덤프에 키가 있음")
    finally:
        httpx.post = real
    dump = "\n".join(st.conn.iterdump())
    if KEY in dump:
        problems.append("정상 경로 DB 덤프에 키가 있음")
    if any(KEY in t for t in resp_texts):
        problems.append(f"API 응답 {sum(KEY in t for t in resp_texts)}건에 키가 있음")
    for f in tmp.rglob("*"):
        if f.is_file() and KEY.encode() in f.read_bytes():
            problems.append(f"결과 파일에 키: {f.name}")
    rec("실패" if problems else "통과", "키 런타임 노출(DB·응답·결과 파일·401 오류 경로)",
        "; ".join(problems) if problems else f"응답 {len(resp_texts)}건·DB 2개·결과 파일에서 키 문자열 0건(401 본문에 키가 되돌아와도 마스킹)")


def check_approve_hardening() -> None:
    import threading
    from tests.fake_llm import s1_script
    problems: list[str] = []
    # (1) 승인 화면 edits에 형식·허용 목록 검증이 있는지(잘못된 날짜·없는 코드는 400, 반영 0건이어야 함)
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    r = c.post(f"/api/runs/{rid}/approve", json={"decision": "approve",
                                                  "edits": {"loss_code": "99", "resign_date": "1999-13-45"}})
    v = c.get("/api/hr/E001").json()
    if r.status_code == 200 or st.count_hr_changes():
        problems.append(f"edits 검증 없음: 상실코드 99·퇴사일 1999-13-45가 승인되어 반영됨(HTTP {r.status_code}, 현재값 {v['상실사유 코드']}/{v['퇴사일']})")
    # (2) 같은 실행에 승인이 동시에 여러 번 들어와도 반영은 1건, 최종 상태는 done
    c, st = make_client(s1_script())
    rid = c.post("/api/runs", json={"request_text": REQ, "ref_date": "2026-12-14", "settings": SETTINGS}).json()["run_id"]
    codes: list[int] = []
    ts = [threading.Thread(target=lambda: codes.append(
        c.post(f"/api/runs/{rid}/approve", json={"decision": "approve"}).status_code)) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    fin = c.get(f"/api/runs/{rid}").json()["run"]["status"]
    if st.count_hr_changes() != 1 or fin != "done" or codes.count(200) != 1:
        problems.append(f"동시 승인 6회: 응답 200 {codes.count(200)}건, hr_changes {st.count_hr_changes()}건, 최종 상태 {fin} (기대 200 1건·반영 1건·done)")
    rec("실패" if problems else "통과", "승인 API 견고성(edits 검증, 동시 승인)",
        "; ".join(problems) if problems else "잘못된 edits 거부, 동시 승인에도 반영 1건")


def check_cache_version() -> None:
    """화면 파일(app.js·style.css)이 main과 다르면 index.html의 ?v=도 main과 달라야 한다(2026-12-14 회고: 올렸다는 보고와 실제 파일이 달랐음)."""
    import subprocess
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if git("rev-parse", "--verify", "origin/main").returncode != 0:
        rec("건너뜀", "화면 캐시 버전", "origin/main 없음")
        return
    def norm(t):
        return (t or "").replace("\r\n", "\n")
    # 작업 브랜치에 따라 파일이 git에 안 올라가 있을 수 있어 git diff 대신 내용을 직접 비교한다(줄바꿈 차이 무시)
    changed = any(
        norm((ROOT / "app" / "static" / f).read_text(encoding="utf-8"))
        != norm(git("show", f"origin/main:my-domain-workflow/app/static/{f}").stdout)
        for f in ("app.js", "style.css"))
    import re as _re
    cur = sorted(set(_re.findall(r"\?v=([0-9a-z]+)", (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8"))))
    main_html = git("show", "origin/main:my-domain-workflow/app/static/index.html").stdout
    old = sorted(set(_re.findall(r"\?v=([0-9a-z]+)", main_html)))
    if len(cur) != 1:
        rec("실패", "화면 캐시 버전", f"index.html의 ?v= 값이 하나로 맞지 않음: {cur}")
    elif changed and cur == old:
        rec("실패", "화면 캐시 버전", f"app.js·style.css가 main과 다른데 ?v={cur[0]}가 main과 같음 → 올려야 함")
    else:
        rec("통과", "화면 캐시 버전", f"?v={cur[0]} (main {old}, 화면 파일 변경 {'있음' if changed else '없음'})")


def check_pending() -> None:
    for fn in (check_contract, check_approval_gate, check_preview_mismatch, check_approve_hardening, check_limits,
               check_retry_rules, check_key_leak_runtime):
        try:
            fn()
        except Exception as e:
            import traceback
            rec("실패", fn.__name__, f"검사 중 예외 {type(e).__name__}: {e} @ {traceback.format_exc().splitlines()[-3].strip()}")


def main() -> int:
    for fn in (check_pytest, check_env_ignored, check_key_not_leaked, check_data, check_calc_edges, check_cache_version,
               check_pending):
        try:
            fn()
        except Exception as e:  # 검사 자체의 오류도 실패로 남긴다
            rec("실패", fn.__name__, f"검사 중 예외 {type(e).__name__}: {e}")
    n = {s: sum(1 for r in results if r[0] == s) for s in ("통과", "실패", "건너뜀")}
    print(f"요약: 통과 {n['통과']}, 실패 {n['실패']}, 건너뜀 {n['건너뜀']}")
    return 1 if n["실패"] else 0


if __name__ == "__main__":
    sys.exit(main())
