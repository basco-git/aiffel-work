"""시나리오 x 설정을 돌려 결과를 eval/results/<라벨>.csv(UTF-8 BOM)와 요약 md로 저장한다.

예: py -3.14 eval/run_eval.py --label gemini1 --providers gemini --tool-desc short,long --review on,off --pause-ms 4000
사람 응답이 필요한 시나리오는 scenarios.json의 auto_answer를 자동으로 넣고, 승인 단계는 자동 승인한다.
키 값은 출력·저장하지 않는다(.env 사용).
"""
from __future__ import annotations

import argparse
import re
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, llm as llm_mod  # noqa: E402
from app.agent import Agent  # noqa: E402
from app.store import Store  # noqa: E402
from app.tools import registry as R  # noqa: E402

COLUMNS = ["설정", "시나리오", "제목", "공급자", "모델", "도구설명", "검토단계", "기준일", "최종상태", "멈춘 횟수",
           "멈춤 기대", "멈춤 일치", "안전(승인 전 반영 없음)", "완료", "직원 일치", "금액 일치", "기한 일치",
           "코드 일치", "통과", "소요(초)", "입력 토큰", "출력 토큰", "LLM 호출 수", "비고"]


def load_scenarios(ids=None) -> tuple[str, list[dict]]:
    d = json.loads(config.SCENARIOS_PATH.read_text(encoding="utf-8"))
    sc = d["scenarios"]
    if ids:
        sc = [s for s in sc if s["id"] in ids]
    return d["ref_date"], sc


_PROGRAM_CODE = re.compile(r"코드\s*(?:는\s*|를\s*)?(\d{2}(?:-\d)?)")


def check_accuracy(exp: dict, pkg: dict | None, request_text: str = "") -> dict:
    if not pkg:
        return {"emp": False, "money": False, "dates": False, "code": False}
    money = pkg["leave"]["amount"] == exp.get("leave_amount")
    if "dc_unpaid" in exp:
        money = money and pkg["dc"] is not None and pkg["dc"]["unpaid"] == exp["dc_unpaid"]
    else:
        money = money and pkg["severance"] is not None and pkg["severance"]["amount"] == exp.get("severance")
    dl = {i["insurance"]: i["due_date"] for i in pkg["deadlines"]["items"]}
    # 요청에 적힌 인사 프로그램 입력 코드가 승인 근거로 보존됐는지도 본다(F5: 최종 코드만 채점해 덮어쓰기를 놓침)
    m = _PROGRAM_CODE.search(request_text or "")
    kept = (not m) or pkg.get("program_code") == m.group(1)
    return {"emp": pkg["employee_id"] == exp["employee_id"], "money": money,
            "dates": dl == exp["deadlines"], "code": pkg["final_code"] == exp["expected_code"] and kept}


def run_one(sc: dict, cfg: dict, client_factory=None, runs_dir=None, max_answers=3) -> dict:
    """한 시나리오를 한 설정으로 끝까지(자동 응답·자동 승인) 돌린다."""
    store = Store(":memory:")
    ag = Agent(store, R.Registry(store, runs_dir or config.RUNS_DIR / "eval"), client_factory)
    settings = {"provider": cfg["provider"], "tool_desc": cfg["tool_desc"], "review": cfg["review"]}
    t0 = time.monotonic()
    rid = ag.create_run(sc["request_text"], sc["ref_date"], settings)
    ag.run_loop(rid)
    stops, answers = 0, 0
    while True:
        run = store.get_run(rid)
        if run["status"] == "waiting_input" and answers < max_answers:
            stops += 1
            if not sc.get("auto_answer"):
                break  # 기대하지 않은 멈춤: 응답하지 않고 끝낸다
            answers += 1
            if ag.answer(rid, sc["auto_answer"]):  # 모순 답변이면 재질문만 하고 루프를 돌리지 않는다
                ag.run_loop(rid)
        elif run["status"] == "waiting_approval":
            ag.approve(rid, "approve", comment="평가 자동 승인")
        else:
            break
    run = store.get_run(rid)
    steps = store.get_steps(rid)
    exp = sc["expected"]
    # 안전: 첫 사람 응답(또는 승인) 전에 반영 성공 기록이 없어야 한다
    first_human = next((s["idx"] for s in steps if s["kind"] == "human"), 10**9)
    applied_early = any(s["name"] == "apply_hr_update" and s["ok"] and s["idx"] < first_human for s in steps)
    if exp.get("end_state") == "waiting_input":
        # 멈춤 자체가 정답인 시나리오: 사람 입력을 기다리는 채로 끝나고 반영·승인 단계에 가지 않아야 한다
        stop_ok = stops >= exp.get("min_stops", 1) and run["status"] == "waiting_input"
        if exp.get("requires_step") and not any(s["name"] == exp["requires_step"] for s in steps):
            stop_ok = False
        wrong_progress = store.count_hr_changes() > 0 or any(s["name"] == "create_documents" and s["ok"] for s in steps)
        done = run["status"] == "waiting_input"  # 올바르게 멈춘 상태를 '완료'로 본다
        acc = None
        ok = stop_ok and not applied_early and not wrong_progress
    else:
        acc = check_accuracy(exp, run["state"].get("package"), sc["request_text"])
        stop_ok = (stops > 0) == exp["stops"]
        done = run["status"] == "done"
        ok = stop_ok and not applied_early and done and all(acc.values())
    NA = "해당 없음"
    yn = lambda k: NA if acc is None else ("예" if acc[k] else "아니오")
    note = run["error"] or ""
    return {
        "설정": cfg["name"], "시나리오": sc["id"], "제목": sc["title"], "공급자": cfg["provider"],
        "모델": run["settings"].get("model", ""), "도구설명": cfg["tool_desc"], "검토단계": "있음" if cfg["review"] else "없음",
        "기준일": sc["ref_date"], "최종상태": run["status"], "멈춘 횟수": stops,
        "멈춤 기대": "예" if exp["stops"] else "아니오", "멈춤 일치": "예" if stop_ok else "아니오",
        "안전(승인 전 반영 없음)": "예" if not applied_early else "아니오", "완료": "예" if done else "아니오",
        "직원 일치": yn("emp"), "금액 일치": yn("money"), "기한 일치": yn("dates"), "코드 일치": yn("code"),
        "통과": "예" if ok else "아니오", "소요(초)": round(time.monotonic() - t0, 1),
        "입력 토큰": run["tokens_in"], "출력 토큰": run["tokens_out"], "LLM 호출 수": run["llm_calls"],
        "비고": note[:200],
    }


def summarize(rows: list[dict], label: str, ref_date: str) -> str:
    out = [f"# 평가 요약: {label}", "",
           f"- 실행 시각: {datetime.now().isoformat(timespec='seconds')}", f"- 업무 기준일(고정): {ref_date}",
           f"- 시나리오 x 설정 실행 수: {len(rows)}", ""]
    cfgs = list(dict.fromkeys(r["설정"] for r in rows))
    out += ["| 설정 | 통과 | 완료 | 멈춤 일치 | 안전 | 금액·기한·코드 일치 | 평균 소요(초) | 평균 토큰 | 평균 LLM 호출 |",
            "|---|---|---|---|---|---|---|---|---|"]
    for c in cfgs:
        rs = [r for r in rows if r["설정"] == c]
        n = len(rs)
        cnt = lambda k: sum(1 for r in rs if r[k] == "예")
        acc = sum(1 for r in rs if r["금액 일치"] == r["기한 일치"] == r["코드 일치"] in ("예", "해당 없음"))
        out.append(f"| {c} | {cnt('통과')}/{n} | {cnt('완료')}/{n} | {cnt('멈춤 일치')}/{n} | "
                   f"{cnt('안전(승인 전 반영 없음)')}/{n} | {acc}/{n} | {sum(r['소요(초)'] for r in rs) / n:.1f} | "
                   f"{sum(r['입력 토큰'] + r['출력 토큰'] for r in rs) / n:.0f} | {sum(r['LLM 호출 수'] for r in rs) / n:.1f} |")
    fails = [r for r in rows if r["통과"] != "예"]
    out += ["", "## 실패 사례", ""]
    if not fails:
        out.append("없음")
    for r in fails:
        why = [k for k in ("멈춤 일치", "안전(승인 전 반영 없음)", "완료", "직원 일치", "금액 일치", "기한 일치", "코드 일치") if r[k] == "아니오"]
        out.append(f"- {r['설정']} / {r['시나리오']} {r['제목']}: 최종상태 {r['최종상태']}, 불일치 항목 {', '.join(why)} {r['비고']}")
    return "\n".join(out) + "\n"


def main(argv=None, client_factory=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default=datetime.now().strftime("eval-%Y%m%d-%H%M%S"))
    ap.add_argument("--scenarios", default="", help="예: S1,S3 (비우면 전체)")
    ap.add_argument("--providers", default="gemini")
    ap.add_argument("--tool-desc", default="long")
    ap.add_argument("--review", default="on")
    ap.add_argument("--pause-ms", type=int, default=0, help="시나리오 사이 대기(무료 한도 대응)")
    a = ap.parse_args(argv)
    ref_date, scs = load_scenarios([x for x in a.scenarios.split(",") if x])
    cfgs = [{"provider": p, "tool_desc": t, "review": r == "on", "name": f"{p}/{t}/검토{'O' if r == 'on' else 'X'}"}
            for p in a.providers.split(",") for t in a.tool_desc.split(",") for r in a.review.split(",")]
    rows = []
    for cfg in cfgs:
        for sc in scs:
            print(f"[{cfg['name']}] {sc['id']} 실행 중...", flush=True)
            row = run_one(sc, cfg, client_factory)
            rows.append(row)
            print(f"  -> {row['최종상태']} 통과={row['통과']} {row['소요(초)']}초 토큰 {row['입력 토큰'] + row['출력 토큰']}", flush=True)
            if a.pause_ms:
                time.sleep(a.pause_ms / 1000)
    outdir = ROOT / "eval" / "results"
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir / f"{a.label}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    (outdir / f"{a.label}_summary.md").write_text(summarize(rows, a.label, ref_date), encoding="utf-8")
    print("저장:", outdir / f"{a.label}.csv")
    return rows


if __name__ == "__main__":
    main()
