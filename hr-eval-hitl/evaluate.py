"""
50인 스타트업 인사평가 멈춤 기준 검증 스크립트 (evaluate.py)

46번 프로젝트 필수 요건 검증:
1. 정답(should_stop)이 라벨링된 50명의 직원 데이터셋(data/employees.json)에 대해 LLM 판정을 수행한다.
2. LLM 판정의 확률적 변동성을 확인하기 위해 동일한 50건에 대해 2회 반복 실행(Run 1, Run 2)한다.
3. 5가지 멈춤 기준 조합(A~E)별로 개입률, 미탐(FN), 오탐(FP), 정확도(Accuracy)를 비교한다.
4. 결과를 콘솔에 표로 출력하고 data/eval_results.json에 저장한다.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv

from agent import (
    DATA_DIR,
    GRADE_TO_NUM,
    compute_quantitative_metrics,
    invoke_eval_llm,
    stop_reasons,
)

load_dotenv(Path(__file__).resolve().parent / ".env")


def stop_reasons_strict_all_non_b(emp: dict, metrics: dict, judgment: dict) -> list[str]:
    """대조군 E (과잉 기준): B등급이 아닌 모든 건(S, A, C, D) + 기본 4대 기준 모두 멈춤."""
    reasons = stop_reasons(emp, metrics, judgment)
    if judgment["grade"] in ("A", "C"):
        reasons.append(f"과잉 기준 — 비표준 등급({judgment['grade']})")
    return reasons


RULE_SETS = [
    (
        "기준 A: 극단 등급(S/D)만",
        lambda e, m, j: stop_reasons(e, m, j, {"extreme_grade"}),
    ),
    (
        "기준 B: 극단 + 평가자 충돌·편향",
        lambda e, m, j: stop_reasons(e, m, j, {"extreme_grade", "evaluator_conflict"}),
    ),
    (
        "기준 C: 극단 + 충돌·편향 + 결측·AI불확실",
        lambda e, m, j: stop_reasons(e, m, j, {"extreme_grade", "evaluator_conflict", "data_or_ai_uncertainty"}),
    ),
    (
        "기준 D (채택): 4대 기준 전체 (극단+충돌+결측+예외/급변)",
        lambda e, m, j: stop_reasons(e, m, j),
    ),
    (
        "기준 E (과잉 대조군): 4대 기준 + A/C 등급까지 멈춤",
        stop_reasons_strict_all_non_b,
    ),
]


def run_llm_batch(employees: list[dict], provider: str, max_workers: int = 6) -> list[dict]:
    """50명에 대해 LLM 판정을 병렬 실행한다."""
    results: dict[str, dict] = {}

    def _worker(emp: dict):
        metrics = compute_quantitative_metrics(emp)
        j = invoke_eval_llm(emp, metrics, provider=provider).model_dump()
        return emp["emp_id"], {"metrics": metrics, "judgment": j}

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_worker, e) for e in employees]
        for fut in as_completed(futures):
            emp_id, data = fut.result()
            results[emp_id] = data

    return [results[e["emp_id"]] for e in employees]


def evaluate_rule_set(employees: list[dict], judged: list[dict], fn) -> dict:
    stopped = 0
    missed = []
    false_stop = []

    for emp, item in zip(employees, judged):
        reasons = fn(emp, item["metrics"], item["judgment"])
        is_stopped = bool(reasons)
        if is_stopped:
            stopped += 1
        if emp["should_stop"] and not is_stopped:
            missed.append({"emp_id": emp["emp_id"], "name": emp["name"], "tag": emp["scenario_tag"], "ai_grade": item["judgment"]["grade"]})
        elif is_stopped and not emp["should_stop"]:
            false_stop.append({"emp_id": emp["emp_id"], "name": emp["name"], "tag": emp["scenario_tag"], "ai_grade": item["judgment"]["grade"], "reasons": reasons})

    n = len(employees)
    correct = n - len(missed) - len(false_stop)
    return {
        "total": n,
        "stopped": stopped,
        "intervention_rate": round(stopped / n * 100, 1),
        "missed_count": len(missed),
        "false_stop_count": len(false_stop),
        "accuracy": round(correct / n * 100, 1),
        "missed": missed,
        "false_stop": false_stop,
    }


def main():
    provider = os.getenv("LLM_PROVIDER", "anthropic")
    employees_path = DATA_DIR / "employees.json"
    with employees_path.open(encoding="utf-8") as f:
        employees = json.load(f)

    n_stop_gt = sum(1 for e in employees if e["should_stop"])
    print(f"=== 50인 스타트업 인사평가 멈춤 기준 검증 (Provider: {provider}) ===")
    print(f"총 대상: {len(employees)}명 (정답 should_stop=True: {n_stop_gt}명, False: {len(employees)-n_stop_gt}명)\n")

    runs_judged = []
    for run_idx in (1, 2):
        t0 = time.time()
        print(f"[Run {run_idx}] 50명 LLM 판정 실행 중...")
        judged = run_llm_batch(employees, provider=provider, max_workers=6)
        elapsed = round(time.time() - t0, 1)
        print(f"[Run {run_idx}] 완료 ({elapsed}초)\n")
        runs_judged.append(judged)

    # Run 1 vs Run 2 등급 변동성(흔들림) 계산
    grade_diffs = []
    for emp, j1, j2 in zip(employees, runs_judged[0], runs_judged[1]):
        g1, g2 = j1["judgment"]["grade"], j2["judgment"]["grade"]
        if g1 != g2:
            grade_diffs.append({"emp_id": emp["emp_id"], "name": emp["name"], "run1": g1, "run2": g2})

    summary = {"provider": provider, "total": len(employees), "gt_stop": n_stop_gt, "grade_diffs": grade_diffs, "runs": []}

    for run_idx, judged in enumerate(runs_judged, start=1):
        print(f"--- [Run {run_idx}] 기준별 개입률 · 미탐(FN) · 오탐(FP) 비교 ---")
        print(f"{'기준명':<44} | {'개입률':>10} | {'미탐(FN)':>8} | {'오탐(FP)':>8} | {'정확도':>7}")
        print("-" * 92)
        run_table = []
        for name, fn in RULE_SETS:
            res = evaluate_rule_set(employees, judged, fn)
            run_table.append({"rule_name": name, **res})
            print(
                f"{name:<44} | {res['stopped']:>2}/{res['total']} ({res['intervention_rate']:>4.1f}%) | "
                f"{res['missed_count']:>6}건 | {res['false_stop_count']:>6}건 | {res['accuracy']:>5.1f}%"
            )
        print()
        summary["runs"].append({"run": run_idx, "results": run_table})

    print(f"=== Run 1 vs Run 2 LLM 등급 변동성: {len(grade_diffs)}/{len(employees)}건 변동 ===")
    for d in grade_diffs:
        print(f"  - {d['emp_id']} {d['name']}: Run1={d['run1']} → Run2={d['run2']}")

    out_path = DATA_DIR / "eval_results.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\n검증 결과 저장 완료: {out_path}")


if __name__ == "__main__":
    main()
