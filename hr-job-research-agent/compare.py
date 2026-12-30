"""
에이전트 팀 vs 단일 에이전트 비교 실험 스크립트

- data/inputs.json 의 입력 3종에 대해 각각 팀과 단일 에이전트를 N회(기본 2회) 실행
- 단일 에이전트에는 팀이 해당 실행에서 실제로 사용한 총 검색 횟수를 예산으로 동일하게 부여
- 결과 JSON과 마크다운 보고서 산출물을 output/ 폴더에 저장
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from baseline import run_baseline
from graph import PROJECT_DIR, run_team

INPUTS_PATH = PROJECT_DIR / "data" / "inputs.json"
OUTPUT_DIR = PROJECT_DIR / "output"


def score_jd_completeness(report: str) -> dict:
    """최종 표준 직무기술표의 6개 핵심 항목 충족 여부를 코드로 채점한다 (6점 만점)."""
    checks = {
        "직무_개요_정의": bool(re.search(r"직무\s*개요|공통\s*정의|직무\s*정의", report)),
        "핵심_과업": bool(re.search(r"핵심\s*과업|주요\s*업무|책임", report)),
        "필수_스킬": bool(re.search(r"하드\s*스킬|소프트\s*스킬|필수\s*역량|필수\s*스킬", report)),
        "주요_KPI": bool(re.search(r"KPI|성과\s*지표", report, re.IGNORECASE)),
        "레벨_기준": bool(re.search(r"레벨|Junior|Senior|연차", report, re.IGNORECASE)),
        "비교_매트릭스_표": report.count("|") >= 8,
    }
    return {
        "score": sum(checks.values()),
        "max_score": len(checks),
        "details": checks,
    }


def run_comparison(runs_per_input: int = 2, only_ids: list[str] | None = None) -> dict:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    inputs = json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    if only_ids:
        inputs = [item for item in inputs if item["id"] in only_ids]

    all_results: list[dict] = []

    for item in inputs:
        item_id = item["id"]
        query = item["query"]
        print(f"\n{'=' * 70}\n[입력] {item_id} ({item['type']})\n질문: {query}\n{'=' * 70}")

        runs: list[dict] = []
        for run_idx in range(1, runs_per_input + 1):
            print(f"\n--- Run {run_idx}/{runs_per_input}: 에이전트 팀 실행 ---")
            team_out = run_team(query)
            for line in team_out["log"]:
                print(line)

            team_jd = score_jd_completeness(team_out["report"])
            team_searches = max(1, team_out["metrics"]["total_searches"])

            print(f"\n--- Run {run_idx}/{runs_per_input}: 단일 에이전트 실행 (검색 예산={team_searches}) ---")
            base_out = run_baseline(query, search_budget=team_searches)
            base_jd = score_jd_completeness(base_out["report"])
            print(
                f"단일 에이전트 완료 — 검색 {base_out['metrics']['total_searches']}회, "
                f"{base_out['metrics']['total_sec']}s, 토큰 {base_out['metrics']['total_tokens']:,}, "
                f"검증 출처 {base_out['metrics']['unique_verified_urls']}개 (글로벌 {base_out['metrics']['global_verified_urls']}개)"
            )

            # 첫 번째 실행의 결과물은 직접 읽어볼 수 있도록 마크다운 파일로 저장
            if run_idx == 1:
                (OUTPUT_DIR / f"{item_id}_team.md").write_text(team_out["report"], encoding="utf-8")
                (OUTPUT_DIR / f"{item_id}_baseline.md").write_text(base_out["report"], encoding="utf-8")

            runs.append({
                "run": run_idx,
                "team": {
                    "plan_rationale": team_out["plan_rationale"],
                    "plan": team_out["plan"],
                    "drafts": team_out["drafts"],
                    "review_reports": team_out["review_reports"],
                    "log": team_out["log"],
                    "metrics": {**team_out["metrics"], "jd_score": team_jd["score"]},
                    "report_chars": len(team_out["report"]),
                },
                "baseline": {
                    "queries": base_out["queries"],
                    "metrics": {**base_out["metrics"], "jd_score": base_jd["score"]},
                    "report_chars": len(base_out["report"]),
                },
            })

        # 입력별 평균 요약 계산
        def avg(side: str, key: str) -> float:
            vals = [r[side]["metrics"][key] for r in runs]
            return round(sum(vals) / len(vals), 2)

        summary = {
            "team_avg": {
                "total_sec": avg("team", "total_sec"),
                "total_tokens": avg("team", "total_tokens"),
                "total_searches": avg("team", "total_searches"),
                "unique_verified_urls": avg("team", "unique_verified_urls"),
                "global_verified_urls": avg("team", "global_verified_urls"),
                "unverified_citations": avg("team", "unverified_citations"),
                "jd_score": avg("team", "jd_score"),
                "num_sections": avg("team", "num_sections"),
                "num_retries": avg("team", "num_retries"),
            },
            "baseline_avg": {
                "total_sec": avg("baseline", "total_sec"),
                "total_tokens": avg("baseline", "total_tokens"),
                "total_searches": avg("baseline", "total_searches"),
                "unique_verified_urls": avg("baseline", "unique_verified_urls"),
                "global_verified_urls": avg("baseline", "global_verified_urls"),
                "unverified_citations": avg("baseline", "unverified_citations"),
                "jd_score": avg("baseline", "jd_score"),
            },
        }

        all_results.append({
            "id": item_id,
            "type": item["type"],
            "query": query,
            "human_plan": item["human_plan"],
            "runs": runs,
            "summary": summary,
        })

    payload = {"runs_per_input": runs_per_input, "results": all_results}
    out_file = OUTPUT_DIR / "comparison_results.json"
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n비교 결과 저장 완료: {out_file}")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="에이전트 팀 vs 단일 에이전트 비교 실행")
    parser.add_argument("--runs", type=int, default=2, help="입력당 반복 실행 횟수 (기본 2)")
    parser.add_argument("--only", nargs="*", help="특정 입력 ID만 실행")
    args = parser.parse_args()
    run_comparison(runs_per_input=args.runs, only_ids=args.only)
