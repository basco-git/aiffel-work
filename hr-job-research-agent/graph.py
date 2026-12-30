"""
글로벌·산업별 직무 딥리서치 에이전트 팀 (LangGraph 오케스트레이터-워커 패턴)

구조:
  START -> plan (코디네이터) -> [Send 병렬] researcher (워커 1~4명) -> review (코드 기반 점검)
        -> (미달 워커 있으면 1회 재작업 Send) -> synthesize (코디네이터 종합 + 출처 코드 검증) -> END
"""

from __future__ import annotations

import operator
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal, TypedDict
from urllib.parse import urlparse

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langchain_tavily import TavilySearch
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

# 프로젝트 폴더의 .env 로드
PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")

LEAD_MODEL = os.getenv("LEAD_MODEL", "gpt-4o")
WORKER_MODEL = os.getenv("WORKER_MODEL", "gpt-4o-mini")

MAX_SECTIONS = 4      # 동시 워커 최대 수
SEARCH_BUDGET = 4     # 워커 1명당 최대 Tavily 검색 횟수 (코드 상한)
MAX_ROUNDS = 2        # 최대 라운드 수 (1차 조사 + 최대 1회 재작업)

URL_RE = re.compile(r"\[[^\]]*\]\((https?://[^\)\s]+)\)|\[(https?://[^\]\s]+)\]")
KOREAN_DOMAINS = (".kr", "naver.com", "tistory.com", "brunch.co.kr", "wanted.co.kr", "saramin.co.kr", "jobkorea.co.kr")


def extract_cited_urls(text: str) -> list[str]:
    """[https://...] 및 [라벨](https://...) 형식의 인용 URL을 모두 추출한다."""
    return [(m.group(1) or m.group(2)).rstrip(".,;)") for m in URL_RE.finditer(text)]


# ---------------------------------------------------------------------------
# 1. 구조화 출력 스키마
# ---------------------------------------------------------------------------

class SectionPlan(BaseModel):
    title: str = Field(description="비교 축 또는 소주제 제목 (예: '미국 시장 및 O*NET 기준 HRBP', 'Senior(8~12년차) HRBP', '채용담당자(Recruiter)')")
    scope_type: Literal["global_region", "company_scale", "career_level", "multi_role", "sub_role", "single"] = Field(
        description="분할 성격: 권역 비교=global_region, 기업규모=company_scale, 연차·레벨별 통비교=career_level, 다중 직무 일괄조사=multi_role, 세부직무=sub_role, 단일=single"
    )
    search_lang: Literal["en", "ko", "both"] = Field(
        description="주 검색 언어. 미국/유럽/글로벌/일본 등 해외 권역은 en 또는 both, 한국 국내 전용은 ko"
    )
    brief: str = Field(
        description="워커에게 주는 구체적 조사 지시. 어떤 직무표준/시장 자료를 찾고 무엇은 다른 워커에 맡길지 명시"
    )


class Plan(BaseModel):
    rationale: str = Field(description="입력을 이 기준과 개수로 나눈 이유 한 문장")
    sections: list[SectionPlan] = Field(description="분할된 조사 과제 목록 (1~4개)")


class SearchQueries(BaseModel):
    queries: list[str] = Field(description="Tavily에 실행할 짧고 구체적인 검색어 목록")


class JobResearchDraft(BaseModel):
    job_title_local: str = Field(description="해당 권역/시장에서 통용되는 공식 직무명")
    job_definition: str = Field(
        description="직무 정의 (2~3문장, 한국어 작성, 근거 URL을 [https://...]로 문장 끝에 표기)"
    )
    core_tasks: list[str] = Field(
        description="핵심 과업 3~5개. 각 항목 끝에 근거 URL을 [https://...]로 표기"
    )
    hard_skills: list[str] = Field(
        description="필수 하드 스킬/도구/전문 지식 3~5개"
    )
    soft_skills: list[str] = Field(
        description="필수 소프트 스킬/협업·리더십 역량 2~4개"
    )
    kpis: list[str] = Field(
        description="해당 직무의 주요 성과지표(KPI) 2~4개. 가능하면 근거 URL [https://...] 표기"
    )
    level_criteria: str = Field(
        description="연차·레벨 기준 (예: Junior / Mid / Senior 또는 직급별 역할 차이). 근거 URL [https://...] 포함"
    )
    market_notes: str = Field(
        description="해당 권역/기업규모만의 특징, 법·제도·조직문화 차이 (2~3문장, 근거 URL [https://...] 포함)"
    )
    missing: str = Field(
        description="조사 지시 중 검색으로 찾지 못한 점. 다 찾았으면 빈 문자열"
    )


# ---------------------------------------------------------------------------
# 2. LangGraph State 정의
# ---------------------------------------------------------------------------

class ResearchState(TypedDict):
    question: str
    search_budget: int
    max_results: int
    plan_rationale: str
    plan: list[dict]
    todo: list[int]
    round: int
    drafts: Annotated[list[dict], operator.add]
    review_reports: Annotated[list[dict], operator.add]
    report: str
    metrics: dict
    log: Annotated[list[str], operator.add]
    run_started_at: float


class WorkerState(TypedDict):
    question: str
    search_budget: int
    max_results: int
    idx: int
    section: dict
    others: list[str]
    feedback: str
    round: int
    run_started_at: float


# ---------------------------------------------------------------------------
# 3. 프롬프트 정의
# ---------------------------------------------------------------------------

PLAN_PROMPT = f"""너는 글로벌 HR 직무 리서치 팀의 코디네이터다.
사용자의 요청을 분석해 표준 직무기술표(JD·역량 매트릭스)를 만들기 위한 조사 과제를 동적으로 나눈다.

규칙:
1. 소주제는 최소 1개, 최대 {MAX_SECTIONS}개로 나눈다.
2. 단순한 단일 국가·단일 직무 요청이면 억지로 쪼개지 말고 1개(또는 최대 2개)로 배정한다.
3. 비교/일괄 조사 요청이면 입력의 축에 맞춰 나눈다:
   - 글로벌 권역/표준 비교 (예: 미국 O*NET, 유럽 ESCO, 일본, 한국 NCS) -> scope_type="global_region"
   - 기업 규모/산업 비교 (예: 글로벌 빅테크, 국내 대기업, 스타트업) -> scope_type="company_scale"
   - 동일 직무의 연차·레벨별 통비교 (예: Junior / Mid / Senior / Lead) -> scope_type="career_level" (각 레벨마다 워커 1명 배정, 레벨별 역할·의사결정 범위·KPI 차이를 집중 조사)
   - 여러 직무 일괄 조사 (예: HRBP, 채용담당자, C&B, HRD 동시 요청) -> scope_type="multi_role" (선택된 직무마다 워커 1명 배정)
   - 직군 내 세부 직무 비교 -> scope_type="sub_role"
4. '개요, 비교, 결론' 같은 형식 단위로 절대 나누지 않는다. 각 워커는 서로의 결과를 보지 않고 독립적으로 조사할 수 있어야 한다.
5. 미국/유럽/일본/글로벌 빅테크 담당 워커는 반드시 search_lang을 "en" 또는 "both"로 지정해 영어 1차 자료(O*NET, ESCO, 글로벌 채용공고, 리포트 등)를 검색하게 한다.
"""

RESEARCHER_PROMPT_TEMPLATE = """너는 글로벌 HR 직무 리서치 팀의 전문 리서처다. 맡은 단일 비교 축(권역/표준/기업규모/레벨/직무)만 집중 조사한다.

규칙:
1. tavily_search 도구로 최대 {budget}번까지만 검색한다. 검색어는 짧고 구체적으로 작성하고, {budget}번 이내에 충분한 근거가 모이면 즉시 원고를 작성한다.
2. tavily_search에서 한도 초과 오류가 나오면 절대 다시 검색하지 말고, 이미 확보한 검색 결과만으로 즉시 최종 구조화 원고를 제출한다.
3. search_lang이 "en" 또는 "both"이면 반드시 영어 검색어(예: "O*NET HRBP tasks skills", "ESCO Human Resources Business Partner")를 함께 사용해 1차 해외 출처를 확보한다.
4. 다른 워커가 맡은 범위는 조사하지 않는다.
5. 모든 결과는 한국어로 간결하고 밀도 있게 정리하되, 검색 결과에 실제로 등장한 URL만 [https://...] 형식으로 문장 끝에 붙인다. 검색 결과에 없는 URL은 절대 지어내지 않는다.
6. 필수 항목을 빠짐없이 채운다: 직무 정의, 핵심 과업(3~5개), 하드 스킬(3개 이상), 소프트 스킬(2개 이상), KPI(2~3개), 연차/레벨 기준, 권역·시장 특징.
7. 이전 라운드 점검 피드백이 주어졌다면 지적된 부족 항목을 최우선으로 보완한다.
"""

SYNTH_PROMPT = """너는 글로벌 HR 조직설계 수석 컨설턴트(코디네이터)다.
리서처들이 각 권역/시장별로 조사해 올린 구조화 원고를 종합해, HR 실무에 바로 쓸 수 있는 **공통 기준 표준 직무기술표(JD·역량 매트릭스)**를 작성한다.

반드시 아래 마크다운 구조를 따른다:
## 1. 직무 개요 및 공통 정의
- 공통 직무명, 직무 분류(대/중/소분류), 핵심 목적 요약 (근거 [https://...] 유지)

## 2. 표준 직무기술표 (공통 프레임워크)
마크다운 표로 정리: 구분(핵심 과업 / 필수 하드 스킬 / 필수 소프트 스킬 / 주요 KPI / 연차별 레벨 기준) | 공통 표준 내용 | 근거 출처

## 3. 비교 매트릭스 (권역·기업규모 / 연차·레벨 래더 / 다중 직무 R&R)
- 글로벌 권역 또는 기업 규모 비교이면: 권역/규모별 직무명, 핵심 역할 초점, 요구 스킬/도구, KPI, 레벨링 차이를 마크다운 표로 비교한다.
- **연차·레벨별 통비교**이면: Junior / Mid / Senior / Lead 등 **레벨별 Career Ladder 비교표**(책임 범위 · 핵심 과업 · 요구 역량 · 의사결정 권한 · KPI · 승진 포인트)를 마크다운 표로 작성한다.
- **다중 직무 일괄 조사**이면: 요청된 모든 직무의 핵심 정의·과업·필수스킬·KPI를 나란히 비교하는 **직무별 R&R 및 역량 비교표**와 직무 간 협업/경계 포인트를 작성한다.
- 단일 직무이면: 해당 시장 특화 포인트와 채용/운영 시 유의사항을 정리한다.

## 4. HR 실무 적용 제언
- 채용 JD 작성, 역량 평가, 레벨링 설계 시 바로 적용할 수 있는 실무 포인트 3가지

주의:
- 원고에 있는 내용만 사용한다.
- 각 비교 축(권역/기업규모) 원고에 포함된 검증 근거 [https://...] URL을 최소 2개 이상씩 본문과 비교 매트릭스에 반드시 보존하여 옮겨 적는다. (요약 과정에서 출처를 누락하지 말 것)
- 원고에 없는 URL은 절대 지어내지 않는다.
- 비교 매트릭스 마크다운 표의 열 개수가 모든 행에서 정확히 일치하도록 작성한다.
- 맨 아래 출처 목록은 직접 쓰지 않는다 (코드가 자동 생성한다).
"""


# ---------------------------------------------------------------------------
# 4. 유틸리티 함수
# ---------------------------------------------------------------------------

def get_llm(model_name: str, timeout: int = 45) -> ChatOpenAI:
    return ChatOpenAI(model=model_name, temperature=0.2, timeout=timeout, max_retries=1)


def extract_token_usage(messages: list) -> dict:
    """메시지 목록에서 OpenAI 토큰 사용량을 집계한다."""
    in_tok = out_tok = total_tok = 0
    for m in messages:
        usage = getattr(m, "usage_metadata", None)
        if isinstance(usage, dict):
            in_tok += usage.get("input_tokens", 0)
            out_tok += usage.get("output_tokens", 0)
            total_tok += usage.get("total_tokens", 0)
    if total_tok == 0:
        total_tok = in_tok + out_tok
    return {"input_tokens": in_tok, "output_tokens": out_tok, "total_tokens": total_tok}


def search_trace(messages: list) -> tuple[list[str], set[str], int]:
    """실제 실행된 Tavily 검색어, 반환된 URL 집합, 읽은 글자 수를 추출한다."""
    asked: dict[str, str] = {}
    queries: list[str] = []
    found: set[str] = set()
    read_chars = 0

    for m in messages:
        if isinstance(m, AIMessage):
            for c in m.tool_calls:
                asked[c["id"]] = c["args"].get("query", "")
        if isinstance(m, ToolMessage) and m.name == "tavily_search" and m.status != "error":
            queries.append(asked.get(m.tool_call_id, ""))
            content = m.content if isinstance(m.content, str) else str(m.content)
            read_chars += len(content)
            found.update(re.findall(r'"url":\s*"([^"]+)"', content))
    return queries, found, read_chars


def draft_to_text(d: dict) -> str:
    """JobResearchDraft dict를 가독성 좋은 텍스트 원고로 변환한다."""
    lines = [
        f"- 현지/통용 직무명: {d.get('job_title_local', '')}",
        f"- 직무 정의: {d.get('job_definition', '')}",
        "- 핵심 과업:\n  " + "\n  ".join(f"* {t}" for t in d.get("core_tasks", [])),
        "- 필수 하드 스킬: " + ", ".join(d.get("hard_skills", [])),
        "- 필수 소프트 스킬: " + ", ".join(d.get("soft_skills", [])),
        "- 주요 KPI:\n  " + "\n  ".join(f"* {k}" for k in d.get("kpis", [])),
        f"- 연차/레벨 기준: {d.get('level_criteria', '')}",
        f"- 시장/권역 특징: {d.get('market_notes', '')}",
    ]
    if d.get("missing"):
        lines.append(f"- 찾지 못한 점: {d['missing']}")
    return "\n".join(lines)


def is_global_url(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return bool(host) and not any(host.endswith(kd) or kd in host for kd in KOREAN_DOMAINS)


def evaluate_draft_by_code(draft: dict, section: dict) -> list[str]:
    """코드 기반 정량 점검: 미달 항목 목록을 반환한다. 빈 리스트면 통과."""
    issues: list[str] = []
    data = draft.get("structured", {})
    found = set(draft.get("found", []))
    cited = draft.get("cited", [])

    # 1. 필수 스키마 완결성 체크
    if len(data.get("job_definition", "").strip()) < 20:
        issues.append("직무 정의가 비어 있거나 너무 짧음")
    if len(data.get("core_tasks", [])) < 3:
        issues.append(f"핵심 과업 개수 부족 ({len(data.get('core_tasks', []))}개 < 3개)")
    if len(data.get("hard_skills", [])) < 3:
        issues.append(f"필수 하드 스킬 개수 부족 ({len(data.get('hard_skills', []))}개 < 3개)")
    if len(data.get("kpis", [])) < 2:
        issues.append(f"주요 KPI 개수 부족 ({len(data.get('kpis', []))}개 < 2개)")
    if len(data.get("level_criteria", "").strip()) < 10:
        issues.append("연차/레벨 기준 누락")

    # 2. 출처 URL 실존 검증
    verified_cited = [u for u in cited if u in found]
    unverified_cited = [u for u in cited if u not in found]
    if len(set(verified_cited)) < 2:
        issues.append(f"검증된 인용 출처 부족 ({len(set(verified_cited))}개 < 2개)")
    if unverified_cited:
        issues.append(f"검색 결과에 없는 미검증 URL {len(unverified_cited)}건 포함")

    # 3. 해외 권역 영어/글로벌 1차 출처 검증
    if section.get("search_lang") in ("en", "both") and section.get("scope_type") == "global_region":
        global_found = [u for u in found if is_global_url(u)]
        if not global_found:
            issues.append("해외 권역 과제이나 영어/글로벌 1차 출처를 확보하지 못함")

    return issues


def link_citations(body: str, found: set[str], refs: dict[str, int]) -> tuple[str, int, int]:
    """[https://...] 및 [라벨](https://...)을 [번호]로 변환하고 검증/미검증 출처 수를 반환한다."""
    verified = 0
    unverified = 0

    def sub(m: re.Match) -> str:
        nonlocal verified, unverified
        url = (m.group(1) or m.group(2)).rstrip(".,;)")
        if url not in found:
            unverified += 1
            return "[확인 안 된 출처]"
        verified += 1
        refs.setdefault(url, len(refs) + 1)
        return f"[{refs[url]}]"

    return URL_RE.sub(sub, body), verified, unverified


def latest_drafts_by_idx(drafts: list[dict]) -> list[dict]:
    """같은 idx에 재작업 원고가 있으면 최신 라운드 원고만 선택해 정렬한다."""
    by_idx: dict[int, dict] = {}
    for d in drafts:
        idx = d["idx"]
        if idx not in by_idx or d["round"] >= by_idx[idx]["round"]:
            by_idx[idx] = d
    return [by_idx[i] for i in sorted(by_idx)]


# ---------------------------------------------------------------------------
# 5. LangGraph 노드 함수
# ---------------------------------------------------------------------------

def plan_node(state: ResearchState) -> dict:
    """① 기획 노드: 코디네이터가 입력을 보고 1~4개 조사 과제로 동적 분할한다."""
    t0 = time.time()
    lead = get_llm(LEAD_MODEL)
    structured_lead = lead.with_structured_output(Plan, include_raw=True)
    res = structured_lead.invoke([
        {"role": "system", "content": PLAN_PROMPT},
        {"role": "user", "content": state["question"]},
    ])
    parsed: Plan = res["parsed"]
    raw_msg = res["raw"]
    usage = extract_token_usage([raw_msg])

    sections = [s.model_dump() for s in parsed.sections][:MAX_SECTIONS]
    for s in sections:
        s["feedback"] = ""

    lines = [
        f"① 기획 ({time.time() - t0:.1f}s) — 소주제 {len(sections)}개 분할 | 이유: {parsed.rationale}"
    ] + [
        f"     [{i}] {s['title']} ({s['scope_type']}, lang={s['search_lang']})"
        for i, s in enumerate(sections)
    ]

    return {
        "plan_rationale": parsed.rationale,
        "plan": sections,
        "todo": list(range(len(sections))),
        "round": 1,
        "metrics": {"plan_tokens": usage["total_tokens"], "plan_sec": round(time.time() - t0, 2)},
        "log": lines,
    }


QUERY_GEN_PROMPT = """너는 글로벌 HR 직무 리서처다. 맡은 소주제에 대해 웹 검색어만 정확히 {budget}개 생성한다.
- 검색어는 짧고 구체적으로 작성한다.
- search_lang이 "en" 또는 "both"이면 최소 절반 이상은 영어 검색어(예: "O*NET HRBP tasks skills KPI", "ESCO Human Resources Business Partner")로 작성한다.
- 1차 점검 보완 피드백이 있다면 누락된 항목/출처를 보충할 검색어를 우선 포함한다."""


def run_tavily_batch(queries: list[str], max_results: int = 3) -> tuple[list[str], set[str], int, str]:
    """코드 상한으로 잘린 검색어 목록을 병렬 실행해 (실행 쿼리, URL 집합, 읽은 글자수, 텍스트 블록) 반환."""
    tool = TavilySearch(max_results=max_results)

    def _one(q: str) -> tuple[str, list[dict]]:
        try:
            res = tool.invoke({"query": q})
            items = res.get("results", []) if isinstance(res, dict) else []
            return q, items
        except Exception:
            return q, []

    executed: list[str] = []
    found: set[str] = set()
    blocks: list[str] = []
    read_chars = 0

    with ThreadPoolExecutor(max_workers=max(1, len(queries))) as ex:
        for q, items in ex.map(_one, queries):
            executed.append(q)
            for r in items:
                url = r.get("url", "")
                title = r.get("title", "")
                content = (r.get("content", "") or "")[:900]
                if url:
                    found.add(url)
                block = f"[검색어: {q}] {title}\nURL: {url}\n내용: {content}"
                read_chars += len(block)
                blocks.append(block)

    return executed, found, read_chars, "\n\n".join(blocks)


def researcher_node(state: WorkerState) -> dict:
    """② 리서처 노드: [1] 검색어 생성 -> [2] 병렬 Tavily 검색(코드 상한) -> [3] 구조화 원고 작성."""
    started_at = time.time()
    sec = state["section"]
    budget = max(1, int(state.get("search_budget", SEARCH_BUDGET)))
    max_results = max(1, int(state.get("max_results", 3)))
    worker = get_llm(WORKER_MODEL, timeout=45)

    task = (
        f"[전체 요청] {state['question']}\n"
        f"[맡은 비교 축/소주제] {sec['title']}\n"
        f"[분할 성격] {sec['scope_type']} | [권장 검색 언어] {sec['search_lang']}\n"
        f"[조사 지시] {sec['brief']}\n"
        f"[다른 워커가 맡은 범위 (중복 금지)] {', '.join(state['others']) or '없음'}"
    )
    if state.get("feedback"):
        task += f"\n\n[1차 점검 보완 지시 — 반드시 해결할 것]\n{state['feedback']}"

    total_in = total_out = total_tok = 0
    try:
        # 1) 검색어 생성 (정확히 budget개 코드 강제)
        q_res = worker.with_structured_output(SearchQueries, include_raw=True).invoke([
            {"role": "system", "content": QUERY_GEN_PROMPT.format(budget=budget)},
            {"role": "user", "content": task},
        ])
        q_usage = extract_token_usage([q_res["raw"]])
        total_in += q_usage["input_tokens"]
        total_out += q_usage["output_tokens"]
        total_tok += q_usage["total_tokens"]
        planned_queries = [q.strip() for q in q_res["parsed"].queries if q.strip()][:budget]
        if not planned_queries:
            planned_queries = [sec["title"]]

        # 2) 병렬 Tavily 검색
        queries, found, read_chars, search_text = run_tavily_batch(planned_queries, max_results=max_results)

        # 3) 구조화 원고 생성 (1회 LLM 호출 — 무한 루프 불가능)
        draft_res = worker.with_structured_output(JobResearchDraft, include_raw=True).invoke([
            {"role": "system", "content": RESEARCHER_PROMPT_TEMPLATE.format(budget=budget)},
            {
                "role": "user",
                "content": (
                    f"{task}\n\n"
                    f"=== 검색 결과 (반드시 아래에 실제로 나온 URL만 [https://...]로 인용할 것) ===\n"
                    f"{search_text or '(검색 결과 없음)'}"
                ),
            },
        ])
        d_usage = extract_token_usage([draft_res["raw"]])
        total_in += d_usage["input_tokens"]
        total_out += d_usage["output_tokens"]
        total_tok += d_usage["total_tokens"]
        structured = draft_res["parsed"].model_dump()
    except Exception as exc:
        queries, found, read_chars = [], set(), 0
        structured = {
            "job_title_local": sec["title"],
            "job_definition": f"조사 중 일시적 오류가 발생했습니다: {str(exc)[:120]}",
            "core_tasks": [],
            "hard_skills": [],
            "soft_skills": [],
            "kpis": [],
            "level_criteria": "",
            "market_notes": "",
            "missing": f"오류로 인한 미완료: {type(exc).__name__}",
        }
    usage = {"input_tokens": total_in, "output_tokens": total_out, "total_tokens": total_tok}
    ended_at = time.time()
    body = draft_to_text(structured)
    cited = extract_cited_urls(body)

    rel_start = round(started_at - state["run_started_at"], 2)
    rel_end = round(ended_at - state["run_started_at"], 2)
    duration = round(ended_at - started_at, 2)

    draft = {
        "idx": state["idx"],
        "round": state["round"],
        "title": sec["title"],
        "scope_type": sec["scope_type"],
        "search_lang": sec["search_lang"],
        "brief": sec["brief"],
        "feedback_received": state.get("feedback", ""),
        "structured": structured,
        "body": body,
        "queries": queries,
        "found": sorted(found),
        "cited": cited,
        "read_chars": read_chars,
        "tokens": usage,
        "started_at": rel_start,
        "ended_at": rel_end,
        "duration_sec": duration,
    }

    log_line = (
        f"   ② 워커[R{state['round']}] «{sec['title'][:22]}» "
        f"검색 {len(queries)}회, {duration:.1f}s, 토큰 {usage['total_tokens']:,}, "
        f"출처 {len(set(cited) & found)}/{len(set(cited))}건"
    )
    return {"drafts": [draft], "log": [log_line]}


def review_node(state: ResearchState) -> dict:
    """③ 점검 노드: 코드로 각 워커 원고의 완결성·출처·언어를 검증하고 미달 워커만 1회 재작업한다."""
    current_drafts = latest_drafts_by_idx(state["drafts"])
    plan = [dict(s) for s in state["plan"]]

    retry_indices: list[int] = []
    report_items: list[dict] = []

    for d in current_drafts:
        idx = d["idx"]
        sec = plan[idx]
        issues = evaluate_draft_by_code(d, sec)
        passed = len(issues) == 0
        report_items.append({
            "idx": idx,
            "title": d["title"],
            "round": state["round"],
            "passed": passed,
            "issues": issues,
        })
        if not passed and state["round"] < MAX_ROUNDS:
            retry_indices.append(idx)
            plan[idx]["feedback"] = "; ".join(issues)

    if state["round"] >= MAX_ROUNDS:
        return {
            "todo": [],
            "review_reports": [{"round": state["round"], "items": report_items, "retried": []}],
            "log": [f"③ 점검 (R{state['round']}) — 라운드 상한({MAX_ROUNDS}) 도달 → 종합으로 이동"],
        }

    if not retry_indices:
        return {
            "todo": [],
            "review_reports": [{"round": state["round"], "items": report_items, "retried": []}],
            "log": [f"③ 점검 (R{state['round']}) — 모든 워커({len(current_drafts)}명) 코드 점검 통과 → 종합으로 이동"],
        }

    retried_titles = [plan[i]["title"] for i in retry_indices]
    log_lines = [
        f"③ 점검 (R{state['round']}) — 기준 미달 워커 {len(retry_indices)}명 재작업 지시 (R{state['round'] + 1})"
    ] + [
        f"     ↻ [{i}] {plan[i]['title']}: {plan[i]['feedback']}" for i in retry_indices
    ]

    return {
        "plan": plan,
        "todo": retry_indices,
        "round": state["round"] + 1,
        "review_reports": [{"round": state["round"], "items": report_items, "retried": retried_titles}],
        "log": log_lines,
    }


def synthesize_node(state: ResearchState) -> dict:
    """④ 종합 노드: 최신 워커 원고를 공통 기준 표준 직무기술표로 통합하고 코드로 출처를 검증한다."""
    t0 = time.time()
    lead = get_llm(LEAD_MODEL)
    final_drafts = latest_drafts_by_idx(state["drafts"])
    notes = "\n\n".join(
        f"=== [비교 축 {d['idx'] + 1}: {d['title']} (round {d['round']})] ===\n{d['body']}"
        for d in final_drafts
    )

    msg = lead.invoke([
        {"role": "system", "content": SYNTH_PROMPT},
        {"role": "user", "content": f"[사용자 요청] {state['question']}\n\n{notes}"},
    ])
    usage = extract_token_usage([msg])
    raw_text = msg.content if isinstance(msg.content, str) else str(msg.content)

    # 모든 워커가 실제로 검색해 받은 URL 전체
    all_found: set[str] = set()
    for d in state["drafts"]:
        all_found.update(d.get("found", []))

    refs: dict[str, int] = {}
    linked_body, verified_cnt, unverified_cnt = link_citations(raw_text, all_found, refs)

    if refs:
        ref_lines = ["\n\n---\n## 5. 검증된 출처 목록"] + [
            f"- [{num}] {url}" for url, num in refs.items()
        ]
        final_report = linked_body + "\n".join(ref_lines)
    else:
        final_report = linked_body

    synth_sec = round(time.time() - t0, 2)
    total_sec = round(time.time() - state["run_started_at"], 2)
    worker_tokens = sum(d["tokens"]["total_tokens"] for d in state["drafts"])
    total_searches = sum(len(d["queries"]) for d in state["drafts"])
    plan_tokens = state.get("metrics", {}).get("plan_tokens", 0)
    total_tokens = plan_tokens + worker_tokens + usage["total_tokens"]

    # 최종 원고 기준 항목 완결성률 및 글로벌 출처 수 계산
    complete_drafts = sum(
        1 for d in final_drafts if len(evaluate_draft_by_code(d, state["plan"][d["idx"]])) == 0
    )
    global_urls_used = [u for u in refs if is_global_url(u)]

    metrics = {
        **state.get("metrics", {}),
        "synth_tokens": usage["total_tokens"],
        "synth_sec": synth_sec,
        "worker_tokens": worker_tokens,
        "total_tokens": total_tokens,
        "total_sec": total_sec,
        "total_searches": total_searches,
        "num_sections": len(state["plan"]),
        "num_worker_runs": len(state["drafts"]),
        "num_retries": len(state["drafts"]) - len(state["plan"]),
        "verified_citations": verified_cnt,
        "unverified_citations": unverified_cnt,
        "unique_verified_urls": len(refs),
        "global_verified_urls": len(global_urls_used),
        "schema_pass_rate": round(complete_drafts / max(len(final_drafts), 1), 2),
    }

    log_line = (
        f"④ 종합 ({synth_sec:.1f}s) — 보고서 {len(final_report):,}자, "
        f"검증 출처 {len(refs)}개 (미검증 {unverified_cnt}건), 총 {total_sec:.1f}s / {total_tokens:,} tok"
    )
    return {"report": final_report, "metrics": metrics, "log": [log_line]}


# ---------------------------------------------------------------------------
# 6. 라우팅 & 그래프 빌드
# ---------------------------------------------------------------------------

def assign_workers(state: ResearchState):
    """plan / review 이후 todo에 남은 소주제마다 Send로 워커를 병렬 실행한다."""
    if not state["todo"]:
        return "synthesize"
    titles = [s["title"] for s in state["plan"]]
    return [
        Send(
            "researcher",
            {
                "question": state["question"],
                "search_budget": state.get("search_budget", SEARCH_BUDGET),
                "max_results": state.get("max_results", 5),
                "idx": i,
                "section": state["plan"][i],
                "others": [t for j, t in enumerate(titles) if j != i],
                "feedback": state["plan"][i].get("feedback", ""),
                "round": state["round"],
                "run_started_at": state["run_started_at"],
            },
        )
        for i in state["todo"]
    ]


def build_graph():
    g = StateGraph(ResearchState)
    g.add_node("plan", plan_node)
    g.add_node("researcher", researcher_node)
    g.add_node("review", review_node)
    g.add_node("synthesize", synthesize_node)

    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", assign_workers, ["researcher", "synthesize"])
    g.add_edge("researcher", "review")
    g.add_conditional_edges("review", assign_workers, ["researcher", "synthesize"])
    g.add_edge("synthesize", END)
    return g.compile()


def initial_state(question: str, search_budget: int = SEARCH_BUDGET, max_results: int = 5) -> dict:
    return {
        "question": question,
        "search_budget": search_budget,
        "max_results": max_results,
        "plan_rationale": "",
        "plan": [],
        "todo": [],
        "round": 0,
        "drafts": [],
        "review_reports": [],
        "report": "",
        "metrics": {},
        "log": [],
        "run_started_at": time.time(),
    }


def run_team(question: str, search_budget: int = SEARCH_BUDGET, max_results: int = 5) -> dict:
    """에이전트 팀 전체 파이프라인 실행 진입점."""
    app = build_graph()
    return app.invoke(initial_state(question, search_budget=search_budget, max_results=max_results))


def stream_team(question: str, search_budget: int = SEARCH_BUDGET, max_results: int = 5):
    """노드 실행 단위로 진행 상황(node_name, update)과 최종 상태를 yield한다."""
    app = build_graph()
    state = initial_state(question, search_budget=search_budget, max_results=max_results)
    for event in app.stream(state, stream_mode="updates"):
        for node_name, update in event.items():
            # 누적 필드(list)와 덮어쓰기 필드를 상태에 반영
            for k, v in update.items():
                if k in ("drafts", "review_reports", "log"):
                    state[k] = state[k] + v
                else:
                    state[k] = v
            yield node_name, update, state


if __name__ == "__main__":
    sample_q = "한국 IT 스타트업 주니어 백엔드 개발자 1개 직무의 표준 직무기술표를 작성해줘."
    out = run_team(sample_q)
    for line in out["log"]:
        print(line)
    print("\n" + out["report"][:1200])
