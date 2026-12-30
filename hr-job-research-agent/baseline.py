"""
비교 대조군: 단일 에이전트 (Baseline)

공정 비교 조건:
- 모델: 코디네이터와 동일한 큰 모델(LEAD_MODEL) 사용
- 도구: 동일한 TavilySearch(max_results=5) 사용
- 검색 예산: 에이전트 팀이 실제로 사용한 총 검색 횟수(search_budget)를 ToolCallLimitMiddleware로 동일하게 부여
- 출처 검증: 팀과 동일한 link_citations() 코드 검증 적용
"""

from __future__ import annotations

import time

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_tavily import TavilySearch

from graph import (
    LEAD_MODEL,
    extract_token_usage,
    get_llm,
    is_global_url,
    link_citations,
    search_trace,
)

BASELINE_PROMPT_TEMPLATE = """너는 글로벌 HR 직무 리서치 및 조직설계 전문가다.
사용자의 요청에 따라 혼자서 웹을 검색하고, HR 실무에 바로 쓸 수 있는 **공통 기준 표준 직무기술표(JD·역량 매트릭스)**를 작성한다.

규칙:
1. tavily_search 도구로 최대 {budget}번 검색할 수 있다. 해외 권역/글로벌 비교가 포함된 요청이면 영어 검색어도 적극 활용한다.
2. 검색 결과에 실제로 나온 URL만 [https://...] 형식으로 문장 끝에 붙인다. 없는 URL은 절대 지어내지 않는다.
3. 반드시 아래 마크다운 구조를 따른다:
## 1. 직무 개요 및 공통 정의
- 공통 직무명, 직무 분류(대/중/소분류), 핵심 목적 요약

## 2. 표준 직무기술표 (공통 프레임워크)
마크다운 표로 정리: 구분(핵심 과업 / 필수 하드 스킬 / 필수 소프트 스킬 / 주요 KPI / 연차별 레벨 기준) | 공통 표준 내용 | 근거 출처

## 3. 권역·시장별 차이점 비교 매트릭스
(비교 축이 2개 이상이면) 각 권역/기업규모별 직무명, 핵심 역할 초점, 요구 스킬/도구, KPI, 레벨링 차이를 마크다운 표로 비교한다.
(단일 직무이면) 해당 시장 특화 포인트와 채용/운영 시 유의사항을 정리한다.

## 4. HR 실무 적용 제언
- 채용 JD 작성, 역량 평가, 레벨링 설계 시 바로 적용할 수 있는 실무 포인트 3가지

4. 맨 아래 출처 목록은 직접 쓰지 않는다 (코드가 자동 생성한다).
"""


def run_baseline(question: str, search_budget: int = 8, model_name: str = LEAD_MODEL) -> dict:
    """단일 에이전트 실행 진입점."""
    budget = max(1, int(search_budget))
    t0 = time.time()

    agent = create_agent(
        get_llm(model_name),
        tools=[TavilySearch(max_results=5)],
        system_prompt=BASELINE_PROMPT_TEMPLATE.format(budget=budget),
        middleware=[ToolCallLimitMiddleware(tool_name="tavily_search", run_limit=budget)],
    )

    result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    total_sec = round(time.time() - t0, 2)

    messages = result["messages"]
    queries, found, read_chars = search_trace(messages)
    usage = extract_token_usage(messages)

    last_msg = messages[-1]
    raw_text = last_msg.content if isinstance(last_msg.content, str) else str(last_msg.content)

    refs: dict[str, int] = {}
    linked_body, verified_cnt, unverified_cnt = link_citations(raw_text, found, refs)

    if refs:
        ref_lines = ["\n\n---\n## 5. 검증된 출처 목록"] + [
            f"- [{num}] {url}" for url, num in refs.items()
        ]
        final_report = linked_body + "\n".join(ref_lines)
    else:
        final_report = linked_body

    global_urls_used = [u for u in refs if is_global_url(u)]

    metrics = {
        "model": model_name,
        "search_budget": budget,
        "total_searches": len(queries),
        "read_chars": read_chars,
        "total_tokens": usage["total_tokens"],
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "total_sec": total_sec,
        "verified_citations": verified_cnt,
        "unverified_citations": unverified_cnt,
        "unique_verified_urls": len(refs),
        "global_verified_urls": len(global_urls_used),
    }

    return {
        "question": question,
        "queries": queries,
        "found": sorted(found),
        "report": final_report,
        "metrics": metrics,
    }


if __name__ == "__main__":
    sample_q = "한국 IT 스타트업 주니어 백엔드 개발자 1개 직무의 표준 직무기술표를 작성해줘."
    out = run_baseline(sample_q, search_budget=4)
    print("Metrics:", out["metrics"])
    print("\n" + out["report"][:1200])
