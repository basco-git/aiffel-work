"""
글로벌·산업별 직무 딥리서치 에이전트 팀 — 데모 화면 (Streamlit)

실행 방법:
  streamlit run app.py
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque

import streamlit as st

from baseline import run_baseline
from compare import OUTPUT_DIR, score_jd_completeness
from graph import (
    LEAD_MODEL,
    MAX_ROUNDS,
    MAX_SECTIONS,
    PROJECT_DIR,
    SEARCH_BUDGET,
    WORKER_MODEL,
    stream_team,
)

# Streamlit Community Cloud Secrets -> os.environ 동기화 (로컬 .env와 모두 호환)
try:
    for _k in ("OPENAI_API_KEY", "TAVILY_API_KEY", "LEAD_MODEL", "WORKER_MODEL", "MAX_RUNS_PER_HOUR", "MAX_RUNS_PER_DAY"):
        if not os.getenv(_k) and _k in st.secrets:
            os.environ[_k] = str(st.secrets[_k])
except Exception:
    pass

MAX_RUNS_PER_HOUR = int(os.getenv("MAX_RUNS_PER_HOUR", "5"))
MAX_RUNS_PER_DAY = int(os.getenv("MAX_RUNS_PER_DAY", "20"))
DISABLE_RATE_LIMIT = os.getenv("DISABLE_RATE_LIMIT", "").strip().lower() in ("1", "true", "yes")


@st.cache_resource
def get_rate_limiter() -> dict:
    """서버 전체 사용자 공유 호출 제한기 (시간당/일일 상한)."""
    return {"lock": threading.Lock(), "timestamps": deque()}


def get_quota_status() -> dict:
    """현재 남은 시간당/일일 실행 횟수와 다음 리셋까지 남은 분을 반환한다."""
    limiter = get_rate_limiter()
    now = time.time()
    with limiter["lock"]:
        ts: deque[float] = limiter["timestamps"]
        while ts and now - ts[0] > 86400:
            ts.popleft()
        day_used = len(ts)
        hour_ts = [t for t in ts if now - t <= 3600]
        hour_used = len(hour_ts)
        wait_min = int((3600 - (now - hour_ts[0])) / 60) + 1 if hour_used >= MAX_RUNS_PER_HOUR and hour_ts else 0
    return {
        "hour_used": hour_used,
        "hour_left": max(0, MAX_RUNS_PER_HOUR - hour_used),
        "day_used": day_used,
        "day_left": max(0, MAX_RUNS_PER_DAY - day_used),
        "wait_min": wait_min,
    }


def try_consume_quota(cost: int = 1) -> tuple[bool, str]:
    """실행 전 호출 한도를 확인하고 차감한다. 로컬 무제한 모드면 통과."""
    if DISABLE_RATE_LIMIT:
        return True, ""
    limiter = get_rate_limiter()
    now = time.time()
    with limiter["lock"]:
        ts: deque[float] = limiter["timestamps"]
        while ts and now - ts[0] > 86400:
            ts.popleft()
        hour_ts = [t for t in ts if now - t <= 3600]
        if len(hour_ts) + cost > MAX_RUNS_PER_HOUR:
            wait_min = int((3600 - (now - hour_ts[0])) / 60) + 1 if hour_ts else 60
            return False, f"시간당 실행 한도({MAX_RUNS_PER_HOUR}회)에 도달했습니다. 약 {wait_min}분 후 다시 시도하거나 '📊 단일 에이전트 비교 실험 결과' 탭을 확인해 주세요."
        if len(ts) + cost > MAX_RUNS_PER_DAY:
            return False, f"일일 실행 한도({MAX_RUNS_PER_DAY}회)에 도달했습니다. '📊 단일 에이전트 비교 실험 결과' 탭에서 전체 실행 결과를 확인하실 수 있습니다."
        for _ in range(cost):
            ts.append(now)
    return True, ""

INPUTS_PATH = PROJECT_DIR / "data" / "inputs.json"
COMPARISON_PATH = OUTPUT_DIR / "comparison_results.json"

st.set_page_config(
    page_title="글로벌 직무·역량 딥리서치 에이전트 팀",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# 커스텀 CSS (시각적 계층 · 카드 · 파이프라인 배지)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
      .hero-box {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%);
        color: #FFFFFF;
        padding: 20px 24px;
        border-radius: 14px;
        margin-bottom: 16px;
      }
      .hero-title { font-size: 24px; font-weight: 800; margin: 0 0 6px 0; letter-spacing: -0.3px; }
      .hero-sub { font-size: 13.5px; color: #CBD5E1; margin: 0 0 14px 0; }
      .pipe-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
      .pipe-step {
        background: rgba(255,255,255,0.12);
        border: 1px solid rgba(255,255,255,0.22);
        border-radius: 999px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
        color: #F8FAFC;
      }
      .pipe-arrow { color: #93C5FD; font-weight: 700; font-size: 13px; }
      .section-title {
        font-size: 17px;
        font-weight: 700;
        color: #0F172A;
        margin: 18px 0 8px 0;
        padding-bottom: 6px;
        border-bottom: 2px solid #E2E8F0;
      }
      .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 12px 14px;
        box-shadow: 0 1px 2px rgba(15,23,42,0.04);
      }
      .kpi-label { font-size: 12px; color: #64748B; font-weight: 600; }
      .kpi-val { font-size: 22px; font-weight: 800; color: #0F172A; margin-top: 2px; }
      .kpi-sub { font-size: 11px; color: #059669; font-weight: 600; margin-top: 2px; }
    </style>
    """,
    unsafe_allow_html=True,
)


def load_presets() -> list[dict]:
    if INPUTS_PATH.exists():
        return json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    return []


def build_guided_prompt(
    job_name: str,
    modes: list[str],
    region_axes: list[str],
    scale_axes: list[str],
    level_axes: list[str],
    level: str,
    multi_jobs: list[str] | None = None,
    market_scope: str = "글로벌+한국 통합",
) -> str:
    """사용자가 직무명과 1개 이상의 조사·비교 방식을 선택하면 최적화된 리서치 요청을 자동 조립한다."""
    job = job_name.strip() or "HRBP(HR Business Partner)"
    level_txt = "" if level == "전체 레벨 (Junior~Senior)" else f" ({level} 중심)"

    # 아무 방식도 선택하지 않았거나 단일 모드만 선택
    if not modes or modes == ["단일 직무 빠른 생성"]:
        return f"한국 시장 기준 {job}{level_txt} 1개 직무의 표준 직무기술표를 작성해줘."

    active_modes = [m for m in modes if m != "단일 직무 빠른 생성"]
    if not active_modes:
        return f"한국 시장 기준 {job}{level_txt} 1개 직무의 표준 직무기술표를 작성해줘."

    # 1개 방식만 선택한 경우 (기존과 동일한 명확한 프롬프트)
    if len(active_modes) == 1:
        m = active_modes[0]
        if m == "글로벌 권역·표준 비교":
            axes_str = "·".join(region_axes) if region_axes else "미국(O*NET)·유럽(ESCO)·한국(NCS)"
            return (
                f"{job}{level_txt} 직무를 {axes_str} 기준으로 딥리서치해 "
                f"공통 기준 표준 직무기술표(직무정의·핵심과업·필수스킬·KPI·레벨)와 권역별 차이점 비교표를 만들어줘."
            )
        if m == "기업 규모별 비교":
            axes_str = "·".join(scale_axes) if scale_axes else "글로벌 빅테크·국내 대기업·스타트업"
            return (
                f"{job}{level_txt} 직무를 {axes_str} 기준으로 비교해 "
                f"공통 기준 표준 직무기술표와 기업 규모별 역할·역량·KPI 차이점을 정리해줘."
            )
        if m == "연차·레벨별 통비교":
            lvls = " · ".join(level_axes) if level_axes else "Junior(1~3년차) · Mid(4~7년차) · Senior(8~12년차) · Lead(12년차+)"
            return (
                f"{job} 직무를 {market_scope} 기준으로 [{lvls}] 연차·레벨별로 각각 딥리서치해 "
                f"공통 표준 직무기술표와 연차·레벨별 Career Ladder 비교표(책임 범위·핵심 과업·요구 역량·의사결정 권한·KPI·승진 기준)를 작성해줘."
            )
        if m == "다중 직무 일괄 리포트":
            jobs = multi_jobs or ["HRBP", "채용담당자(Recruiter)", "C&B(보상·평가)", "HRD·조직문화"]
            jobs_str = ", ".join(jobs[:MAX_SECTIONS])
            return (
                f"{market_scope} 기준으로 다음 {len(jobs[:MAX_SECTIONS])}개 직무 [{jobs_str}]{level_txt}를 각각 병렬 딥리서치해 "
                f"직무별 핵심 정의·과업·필수스킬·KPI를 통합 정리하고, 직무 간 R&R 경계와 공통/차별 역량 비교 매트릭스 리포트를 만들어줘."
            )

    # 2개 이상 복합 선택: 주 축으로 워커(최대 4명) 병렬 분할 + 보조 축을 각 워커 조사 및 최종 비교표에 통합
    target_desc = (
        f"다음 {len((multi_jobs or [])[:MAX_SECTIONS])}개 직무 [{', '.join((multi_jobs or ['HRBP', '채용담당자'])[:MAX_SECTIONS])}]"
        if "다중 직무 일괄 리포트" in active_modes
        else f"{job} 직무"
    )
    dims: list[str] = []
    if "다중 직무 일괄 리포트" in active_modes:
        dims.append("직무별 R&R 및 공통/차별 역량 비교")
    if "글로벌 권역·표준 비교" in active_modes:
        dims.append(f"글로벌 권역·표준 비교({'·'.join(region_axes) if region_axes else '미국·유럽·한국'})")
    if "기업 규모별 비교" in active_modes:
        dims.append(f"기업 규모별 비교({'·'.join(scale_axes) if scale_axes else '글로벌 빅테크·국내 대기업·스타트업'})")
    if "연차·레벨별 통비교" in active_modes:
        dims.append(f"연차·레벨별 Career Ladder 통비교({' · '.join(level_axes) if level_axes else 'Junior·Mid·Senior·Lead'})")

    return (
        f"{target_desc}에 대해 아래 {len(dims)}개 비교 관점을 모두 반영해 딥리서치하고 통합 표준 직무기술표를 작성해줘:\n"
        + "\n".join(f"- 관점 {i + 1}: {d}" for i, d in enumerate(dims))
        + f"\n(코디네이터는 핵심 비교 축을 기준으로 최대 {MAX_SECTIONS}개 워커를 병렬 분할하되, 각 워커가 나머지 선택 관점도 함께 조사해 최종 보고서에 선택한 모든 관점의 비교 매트릭스를 빠짐없이 정리해줘.)"
    )


def render_timeline_html(drafts: list[dict], total_sec: float) -> str:
    """워커별 병렬 실행 시간 막대(간트 차트)를 들여쓰기 없는 안전한 HTML로 렌더링한다."""
    max_t = max([total_sec] + [d.get("ended_at", 0) for d in drafts] + [1.0])
    colors = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DC2626"]
    ticks = [0.0, max_t * 0.25, max_t * 0.5, max_t * 0.75, max_t]

    tick_html = (
        '<div style="display:flex;align-items:center;margin-bottom:6px;font-size:11px;color:#94A3B8;">'
        '<div style="width:28%;">워커 (라운드)</div>'
        '<div style="width:60%;display:flex;justify-content:space-between;">'
        + "".join(f"<span>{t:.1f}s</span>" for t in ticks)
        + "</div>"
        '<div style="width:12%;text-align:right;">검색/토큰</div>'
        "</div>"
    )

    rows = []
    for d in drafts:
        start = d.get("started_at", 0.0)
        end = d.get("ended_at", start + d.get("duration_sec", 1.0))
        dur = d.get("duration_sec", round(end - start, 2))
        left_pct = min(96.0, (start / max_t) * 100)
        width_pct = max(4.0, ((end - start) / max_t) * 100)
        color = colors[d["idx"] % len(colors)]
        is_retry = d["round"] > 1
        border = "2px dashed #0F172A" if is_retry else "none"
        badge_bg = "#FEF2F2" if is_retry else "#EFF6FF"
        badge_fg = "#B91C1C" if is_retry else "#1D4ED8"
        label = d["title"]
        tok_k = d.get("tokens", {}).get("total_tokens", 0) / 1000
        rows.append(
            f'<div style="display:flex;align-items:center;margin-bottom:8px;font-size:13px;">'
            f'<div style="width:28%;padding-right:10px;display:flex;align-items:center;gap:6px;overflow:hidden;">'
            f'<span style="background:{badge_bg};color:{badge_fg};font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;flex-shrink:0;">R{d["round"]}</span>'
            f'<span style="font-weight:600;color:#1E293B;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="{label}">{label}</span>'
            f"</div>"
            f'<div style="width:60%;background:#F1F5F9;border-radius:6px;height:26px;position:relative;">'
            f'<div style="position:absolute;left:{left_pct:.1f}%;width:{width_pct:.1f}%;height:26px;background:{color};border-radius:6px;border:{border};color:white;font-size:11px;font-weight:600;line-height:26px;padding-left:8px;overflow:hidden;white-space:nowrap;">{start:.1f}s ~ {end:.1f}s ({dur:.1f}s)</div>'
            f"</div>"
            f'<div style="width:12%;text-align:right;color:#475569;font-size:11.5px;">{len(d.get("queries", []))}회 · {tok_k:.1f}k</div>'
            f"</div>"
        )

    legend = (
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;font-size:12px;color:#475569;">'
        f'<span>전체 파이프라인 소요 시간: <b style="color:#0F172A;">{total_sec:.1f}s</b></span>'
        '<span><span style="display:inline-block;width:10px;height:10px;background:#2563EB;border-radius:2px;margin-right:4px;"></span>R1 병렬 조사 &nbsp;&nbsp;'
        '<span style="display:inline-block;width:10px;height:10px;background:#2563EB;border:2px dashed #0F172A;border-radius:2px;margin-right:4px;"></span>R2 코드 점검 재작업</span>'
        "</div>"
    )
    return (
        '<div style="border:1px solid #E2E8F0;border-radius:12px;padding:14px 16px;background:#FFFFFF;">'
        + legend
        + tick_html
        + "".join(rows)
        + "</div>"
    )


def render_bar_compare_html(results: list[dict]) -> str:
    """입력 3종별 팀 vs 단일 에이전트 핵심 지표 시각 비교 바를 렌더링한다."""
    cards = []
    for r in results:
        ta = r["summary"]["team_avg"]
        ba = r["summary"]["baseline_avg"]
        max_sec = max(ta["total_sec"], ba["total_sec"], 1)
        max_url = max(ta["unique_verified_urls"], ba["unique_verified_urls"], 1)
        cards.append(
            f'<div style="flex:1;min-width:260px;border:1px solid #E2E8F0;border-radius:10px;padding:12px 14px;background:#FFFFFF;">'
            f'<div style="font-size:13px;font-weight:700;color:#0F172A;margin-bottom:2px;">{r["id"]}</div>'
            f'<div style="font-size:11px;color:#64748B;margin-bottom:10px;">{r["type"]} · 워커 {int(ta["num_sections"])}명</div>'
            f'<div style="font-size:11px;color:#475569;margin-bottom:3px;">소요 시간 (팀 {ta["total_sec"]:.1f}s vs 단일 {ba["total_sec"]:.1f}s)</div>'
            f'<div style="background:#F1F5F9;border-radius:4px;height:8px;margin-bottom:4px;"><div style="width:{ta["total_sec"]/max_sec*100:.0f}%;background:#2563EB;height:8px;border-radius:4px;"></div></div>'
            f'<div style="background:#F1F5F9;border-radius:4px;height:8px;margin-bottom:10px;"><div style="width:{ba["total_sec"]/max_sec*100:.0f}%;background:#94A3B8;height:8px;border-radius:4px;"></div></div>'
            f'<div style="font-size:11px;color:#475569;margin-bottom:3px;">검증 출처 (팀 {ta["unique_verified_urls"]:.1f}개 vs 단일 {ba["unique_verified_urls"]:.1f}개)</div>'
            f'<div style="background:#F1F5F9;border-radius:4px;height:8px;margin-bottom:4px;"><div style="width:{ta["unique_verified_urls"]/max_url*100:.0f}%;background:#059669;height:8px;border-radius:4px;"></div></div>'
            f'<div style="background:#F1F5F9;border-radius:4px;height:8px;"><div style="width:{ba["unique_verified_urls"]/max_url*100:.0f}%;background:#94A3B8;height:8px;border-radius:4px;"></div></div>'
            f"</div>"
        )
    return (
        '<div style="display:flex;gap:12px;flex-wrap:wrap;margin:10px 0 16px 0;">'
        + "".join(cards)
        + "</div>"
    )


def render_team_result(out: dict, show_report: bool = True) -> None:
    """에이전트 팀 실행 결과(4단계 패턴 전체)를 시각화한다."""
    metrics = out.get("metrics", {})

    # 상단 KPI 카드 5개
    c1, c2, c3, c4, c5 = st.columns(5)
    kpis = [
        (c1, "분할 워커 수", f"{metrics.get('num_sections', len(out.get('plan', [])))}명", "동적 태스크 분할"),
        (c2, "코드 점검 재작업", f"{metrics.get('num_retries', 0)}회", f"상한 {MAX_ROUNDS - 1}회 제한"),
        (c3, "총 웹 검색", f"{metrics.get('total_searches', 0)}회", f"워커당 ≤ {SEARCH_BUDGET}회"),
        (c4, "총 소요 시간", f"{metrics.get('total_sec', 0):.1f}s", f"총 {metrics.get('total_tokens', 0):,} tok"),
        (c5, "검증된 출처", f"{metrics.get('unique_verified_urls', 0)}개", f"글로벌 {metrics.get('global_verified_urls', 0)}개 · 미검증 {metrics.get('unverified_citations', 0)}건"),
    ]
    for col, label, val, sub in kpis:
        col.markdown(
            f'<div class="kpi-card"><div class="kpi-label">{label}</div><div class="kpi-val">{val}</div><div class="kpi-sub">{sub}</div></div>',
            unsafe_allow_html=True,
        )

    # ① 기획 단계
    st.markdown('<div class="section-title">① 코디네이터 기획 — 동적 태스크 분할</div>', unsafe_allow_html=True)
    if out.get("plan_rationale"):
        st.info(f"**분할 판단 근거**: {out['plan_rationale']}")

    plan = out.get("plan", [])
    if plan:
        cols = st.columns(min(len(plan), 4))
        for i, sec in enumerate(plan):
            with cols[i % len(cols)]:
                st.markdown(
                    f'<div style="border:1px solid #BFDBFE;background:#EFF6FF;border-radius:10px;padding:12px;min-height:130px;">'
                    f'<div style="font-size:11px;color:#1D4ED8;font-weight:700;">WORKER #{i + 1} · {sec.get("scope_type", "")} · lang={sec.get("search_lang", "")}</div>'
                    f'<div style="font-size:14px;font-weight:700;margin:5px 0 6px 0;color:#0F172A;">{sec["title"]}</div>'
                    f'<div style="font-size:12px;color:#334155;line-height:1.45;">{sec["brief"]}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

    # ② 병렬 타임라인
    st.markdown('<div class="section-title">② 워커 병렬 실행 타임라인</div>', unsafe_allow_html=True)
    drafts = out.get("drafts", [])
    if drafts:
        st.markdown(
            render_timeline_html(drafts, metrics.get("total_sec", 1.0)),
            unsafe_allow_html=True,
        )

    # ③~④ 상세 탭 구성 (수직 스크롤 과다 방지)
    tab_names = ["③ 코드 품질 점검", "워커별 상세 원고 & 검색어"]
    if show_report and out.get("report"):
        tab_names.insert(0, "④ 최종 표준 직무기술표")
    sub_tabs = st.tabs(tab_names)
    t_idx = 0

    if show_report and out.get("report"):
        with sub_tabs[t_idx]:
            st.markdown(out["report"])
            st.download_button(
                label="📥 표준 직무기술표 Markdown 다운로드",
                data=out["report"],
                file_name="standardized_jd_report.md",
                mime="text/markdown",
            )
        t_idx += 1

    with sub_tabs[t_idx]:
        for rep in out.get("review_reports", []):
            st.markdown(f"**Round {rep['round']} 코드 점검 결과**")
            for item in rep.get("items", []):
                if item["passed"]:
                    st.success(f"PASS — [{item['idx'] + 1}] {item['title']} (필수 6개 항목 · 출처 검증 통과)")
                else:
                    st.error(f"RETRY/FAIL — [{item['idx'] + 1}] {item['title']} | 사유: {', '.join(item['issues'])}")
    t_idx += 1

    with sub_tabs[t_idx]:
        for d in drafts:
            title = (
                f"[R{d['round']}] Worker #{d['idx'] + 1}: {d['title']} "
                f"— {d['duration_sec']:.1f}s | 검색 {len(d['queries'])}회 | "
                f"토큰 {d['tokens']['total_tokens']:,} | 출처 {len(set(d['cited']) & set(d['found']))}건"
            )
            with st.expander(title, expanded=False):
                st.markdown(f"**받은 지시**: {d['brief']}")
                if d.get("feedback_received"):
                    st.warning(f"**1차 코드 점검 보완 지시**: {d['feedback_received']}")
                st.markdown("**실행한 검색어**: " + (" / ".join(f"`{q}`" for q in d["queries"]) or "없음"))
                st.markdown(d["body"])


# ---------------------------------------------------------------------------
# 사이드바 (상태 · 설정 · 빠른 예시)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### ⚙️ 시스템 상태")
    ok_openai = bool(os.getenv("OPENAI_API_KEY"))
    ok_tavily = bool(os.getenv("TAVILY_API_KEY"))
    quota = get_quota_status()
    if DISABLE_RATE_LIMIT:
        limit_md = "- **실행 한도**: `♾️ 로컬 무제한`"
    else:
        limit_md = (
            f"- **시간당 잔여 한도**: `{quota['hour_left']}/{MAX_RUNS_PER_HOUR}회`\n"
            f"- **일일 잔여 한도**: `{quota['day_left']}/{MAX_RUNS_PER_DAY}회`"
        )
    st.markdown(
        f"- OpenAI API: {'🟢 연결됨' if ok_openai else '🔴 미설정'}\n"
        f"- Tavily API: {'🟢 연결됨' if ok_tavily else '🔴 미설정'}\n"
        f"{limit_md}"
    )
    if not DISABLE_RATE_LIMIT and quota["hour_left"] == 0:
        st.warning(f"시간당 한도 도달 (약 {quota['wait_min']}분 후 초기화)")
    st.divider()
    st.markdown("### ⚡ 조사 속도 모드")
    speed_mode = st.radio(
        "속도 vs 깊이 선택",
        ["⚡ 빠른 모드 (추천 · 2~3배 빠름)", "🔬 심층 모드 (정밀 조사)"],
        index=0,
        label_visibility="collapsed",
    )
    active_budget = 2 if speed_mode.startswith("⚡") else SEARCH_BUDGET
    active_max_results = 3 if speed_mode.startswith("⚡") else 5
    st.caption(f"워커당 검색 최대 {active_budget}회 · 결과 {active_max_results}건 · 병렬 도구 호출")
    st.divider()
    st.markdown("### 🧩 오케스트레이션 설정")
    st.markdown(
        f"- **코디네이터**: `{LEAD_MODEL}`\n"
        f"- **병렬 워커**: `{WORKER_MODEL}`\n"
        f"- **최대 워커**: `{MAX_SECTIONS}명`\n"
        f"- **검색 상한**: `워커당 {active_budget}회`\n"
        f"- **재작업 상한**: `최대 {MAX_ROUNDS - 1}회`"
    )
    st.divider()
    st.markdown("### ⚡ 빠른 직무 예시")
    quick_examples = [
        ("🤖 신생 AI 직군 (FDE·ADE·MLOps·LLMOps)", "", ["다중 직무 일괄 리포트"], [], [], [], ["FDE(Forward Deployed Engineer)", "ADE(AI Deployment Engineer)", "MLOps 엔지니어", "LLMOps 엔지니어"]),
        ("🌐 글로벌 HRBP 비교", "HRBP(HR Business Partner)", ["글로벌 권역·표준 비교"], ["미국(O*NET)", "유럽(ESCO)", "일본", "한국(NCS)"], [], [], []),
        ("🔥 PM 글로벌+연차 복합", "프로덕트 매니저(Product Manager)", ["글로벌 권역·표준 비교", "연차·레벨별 통비교"], ["미국(O*NET)", "유럽(ESCO)", "한국(NCS)"], [], ["Junior (1~3년차)", "Mid (4~7년차)", "Senior (8~12년차)", "Lead·Principal (12년차+)"], []),
        ("🏢 AI 에이전트 기업규모 비교", "AI 에이전트 엔지니어(AI Agent Engineer)", ["기업 규모별 비교"], [], ["글로벌 빅테크", "국내 대기업", "스타트업"], [], []),
        ("📋 HR 4개 직무 일괄 리포트", "", ["다중 직무 일괄 리포트"], [], [], [], ["HRBP", "채용담당자(Recruiter)", "C&B(보상·평가)", "HRD·조직문화"]),
        ("⚡ 단순: 주니어 백엔드", "IT 스타트업 주니어 백엔드 개발자", ["단일 직무 빠른 생성"], [], [], [], []),
    ]
    for btn_label, q_job, q_modes, q_reg, q_scale, q_lvl, q_multi in quick_examples:
        if st.button(btn_label, use_container_width=True):
            st.session_state["g_job"] = q_job
            st.session_state["g_modes"] = q_modes
            if q_reg:
                st.session_state["g_reg_axes"] = q_reg
            if q_scale:
                st.session_state["g_scale_axes"] = q_scale
            if q_lvl:
                st.session_state["g_lvl_axes"] = q_lvl
            if q_multi:
                st.session_state["g_multi_jobs"] = q_multi
            st.session_state["input_mode"] = "간편 직무 입력 (추천)"


# ---------------------------------------------------------------------------
# 히어로 헤더 + 4단계 아키텍처 파이프라인 배지
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero-box">
      <div class="hero-title">🧭 글로벌 직무·역량 딥리서치 에이전트 팀</div>
      <div class="hero-sub">직무명만 입력하면 코디네이터가 권역·기업규모별 워커를 동적 분할해 병렬 조사하고, 코드 기반 품질 검증을 거쳐 공통 표준 직무기술표로 통합합니다.</div>
      <div class="pipe-row">
        <span class="pipe-step">① 코디네이터 기획 (동적 분할)</span>
        <span class="pipe-arrow">→</span>
        <span class="pipe-step">② 워커 병렬 조사 (Send + Tavily)</span>
        <span class="pipe-arrow">→</span>
        <span class="pipe-step">③ 코드 품질 점검 (미달 시 1회 재작업)</span>
        <span class="pipe-arrow">→</span>
        <span class="pipe-step">④ 표준 직무기술표 종합 &amp; 출처 검증</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

view_options = ["🚀 실시간 패턴 데모", "📊 단일 에이전트 비교 실험 결과"]
default_idx = 1 if st.query_params.get("view") == "compare" else 0
active_view = st.radio(
    "화면 전환",
    options=view_options,
    index=default_idx,
    horizontal=True,
    label_visibility="collapsed",
)

# === VIEW 1: 실시간 실행 ===
if active_view == view_options[0]:
    input_mode = st.radio(
        "입력 방식",
        ["간편 직무 입력 (추천)", "자유 프롬프트 직접 입력"],
        horizontal=True,
        key="input_mode",
    )

    if input_mode == "간편 직무 입력 (추천)":
        mode_list = [
            "글로벌 권역·표준 비교",
            "기업 규모별 비교",
            "연차·레벨별 통비교",
            "다중 직무 일괄 리포트",
            "단일 직무 빠른 생성",
        ]
        saved_modes = st.session_state.get("g_modes", [mode_list[0]])
        modes = st.multiselect(
            "조사·비교 방식 선택 (복수 선택 가능 — 여러 관점을 조합해 동시 분석)",
            mode_list,
            default=[m for m in saved_modes if m in mode_list] or [mode_list[0]],
        )
        if len([m for m in modes if m != "단일 직무 빠른 생성"]) >= 2:
            st.info(
                f"🔀 **복합 비교 모드 활성화**: 핵심 축으로 워커(최대 {MAX_SECTIONS}명)를 병렬 분할하고, "
                "함께 선택한 나머지 관점도 각 워커 조사 및 최종 비교 매트릭스에 통합합니다."
            )

        region_axes: list[str] = []
        scale_axes: list[str] = []
        level_axes: list[str] = []
        multi_jobs: list[str] = []
        market_scope = "글로벌+한국 통합"
        job_name = st.session_state.get("g_job", "HRBP(HR Business Partner)")
        level = "전체 레벨 (Junior~Senior)"

        # 1) 대상 직무 입력 (다중 직무 모드 포함 여부에 따라 분기)
        if "다중 직무 일괄 리포트" in modes:
            role_catalog: dict[str, list[str]] = {
                "AI·신생 기술": [
                    "FDE(Forward Deployed Engineer)",
                    "ADE(AI Deployment Engineer)",
                    "AI 에이전트 엔지니어",
                    "MLOps 엔지니어",
                    "LLMOps 엔지니어",
                    "AI 리서치 사이언티스트",
                    "프롬프트/컨텍스트 엔지니어",
                    "AI 세이프티·얼라인먼트 연구원",
                    "로보틱스/피지컬 AI 엔지니어",
                    "AI 솔루션 아키텍트(SA)",
                ],
                "소프트웨어·인프라": [
                    "백엔드 개발자",
                    "프론트엔드 개발자",
                    "풀스택 개발자",
                    "모바일 앱 개발자(iOS/Android)",
                    "클라우드/DevOps 엔지니어",
                    "SRE(사이트 신뢰성 엔지니어)",
                    "플랫폼 엔지니어",
                    "임베디드/펌웨어 엔지니어",
                    "QA/테스트 자동화 엔지니어",
                ],
                "데이터·보안": [
                    "데이터 사이언티스트",
                    "데이터 엔지니어",
                    "데이터 분석가(DA)",
                    "애널리틱스 엔지니어",
                    "BI 개발자",
                    "정보보안/클라우드 보안 엔지니어",
                    "AI 보안·레드팀 엔지니어",
                ],
                "프로덕트·디자인": [
                    "프로덕트 매니저(PM)",
                    "AI 프로덕트 매니저",
                    "테크니컬 PM(TPM)",
                    "프로덕트 오너(PO)",
                    "UX/프로덕트 디자이너",
                    "UX 리서처",
                    "브랜드/그래픽 디자이너",
                ],
                "전략·사업·영업": [
                    "전략기획(Corporate Strategy)",
                    "사업개발(BD)",
                    "신사업 기획",
                    "M&A·투자심사역",
                    "B2B 엔터프라이즈 세일즈",
                    "솔루션 세일즈(SE)",
                    "고객성공 매니저(CSM)",
                    "글로벌 파트너십 매니저",
                ],
                "마케팅·콘텐츠": [
                    "그로스 마케터",
                    "퍼포먼스 마케터",
                    "브랜드 마케터",
                    "프로덕트 마케터(PMM)",
                    "콘텐츠/CRM 마케터",
                    "PR·대외협력 매니저",
                ],
                "경영지원·HR·재무·법무": [
                    "HRBP",
                    "채용담당자(Recruiter)",
                    "C&B(보상·평가)",
                    "HRD·조직문화",
                    "피플 애널리틱스(People Analytics)",
                    "노무·ER 담당자",
                    "FP&A(재무기획분석)",
                    "IR·재무회계",
                    "법무·컴플라이언스·개인정보보호",
                ],
                "운영·SCM·제조·바이오·헬스": [
                    "SCM·공급망 관리",
                    "구매·소싱 매니저",
                    "글로벌 물류·오퍼레이션",
                    "반도체 공정·설계 엔지니어",
                    "배터리·에너지 엔지니어",
                    "바이오·제약 RA(인허가)",
                    "임상시험 매니저(CRA/CRM)",
                    "디지털 헬스케어 기획자",
                ],
            }
            all_roles = [r for roles in role_catalog.values() for r in roles]
            cat_choice = st.selectbox(
                "직군 카테고리 필터 (전체 64개 직무 중 선택하거나 검색)",
                ["전체 직군 (64개)"] + list(role_catalog.keys()),
            )
            visible_roles = all_roles if cat_choice.startswith("전체") else role_catalog[cat_choice]
            saved_multi = [r for r in st.session_state.get("g_multi_jobs", all_roles[:4]) if r in visible_roles]
            default_multi = saved_multi or visible_roles[:4]
            picked_roles = st.multiselect(
                "일괄 조사할 직무 선택 — 키워드 입력으로 빠른 검색 가능 (최대 4개)",
                visible_roles,
                default=default_multi,
                max_selections=MAX_SECTIONS,
            )
            c_custom, c_mkt = st.columns([2, 1])
            custom_roles_str = c_custom.text_input(
                "목록에 없는 직무 직접 추가 (쉼표로 구분)",
                placeholder="예: 조직개발(OD), 피플 애널리틱스",
            )
            market_scope = c_mkt.selectbox("조사 기준 시장", ["글로벌+한국 통합", "한국 시장 중심", "글로벌 시장 중심"])
            extra = [x.strip() for x in custom_roles_str.split(",") if x.strip()]
            multi_jobs = (picked_roles + extra)[:MAX_SECTIONS]
            if len(picked_roles) + len(extra) > MAX_SECTIONS:
                st.warning(f"코드 상한(동시 워커 최대 {MAX_SECTIONS}명)에 따라 앞 {MAX_SECTIONS}개 직무({', '.join(multi_jobs)})가 우선 조사됩니다.")
        else:
            c_job, c_lvl = st.columns([2, 1])
            job_name = c_job.text_input(
                "조사할 직무명만 입력하세요",
                value=st.session_state.get("g_job", "HRBP(HR Business Partner)"),
                placeholder="예: 프로덕트 매니저, 데이터 분석가, 채용담당자, HRBP",
            )
            if "연차·레벨별 통비교" in modes:
                market_scope = c_lvl.selectbox("조사 기준 시장", ["글로벌+한국 통합", "한국 시장 중심", "글로벌 시장 중심"])
            else:
                level = c_lvl.selectbox(
                    "대상 연차/레벨",
                    ["전체 레벨 (Junior~Senior)", "주니어 (1~3년차)", "미드 (4~7년차)", "시니어 (8년차+)"],
                )

        # 2) 선택된 비교 방식별 세부 옵션 동적 표시
        if "글로벌 권역·표준 비교" in modes:
            reg_opts = ["미국(O*NET)", "유럽(ESCO)", "일본", "한국(NCS)"]
            def_reg = [a for a in st.session_state.get("g_reg_axes", reg_opts) if a in reg_opts] or reg_opts
            region_axes = st.multiselect("🌐 비교할 글로벌 권역·직무표준 (최대 4개)", reg_opts, default=def_reg, max_selections=MAX_SECTIONS)

        if "기업 규모별 비교" in modes:
            scale_opts = ["글로벌 빅테크", "국내 대기업", "스타트업", "외국계/중견기업"]
            def_scale = [a for a in st.session_state.get("g_scale_axes", scale_opts[:3]) if a in scale_opts] or scale_opts[:3]
            scale_axes = st.multiselect("🏢 비교할 기업 규모 (최대 4개)", scale_opts, default=def_scale, max_selections=MAX_SECTIONS)

        if "연차·레벨별 통비교" in modes:
            lvl_opts = ["Junior (1~3년차)", "Mid (4~7년차)", "Senior (8~12년차)", "Lead·Principal (12년차+)"]
            def_lvl = [a for a in st.session_state.get("g_lvl_axes", lvl_opts) if a in lvl_opts] or lvl_opts
            level_axes = st.multiselect("📈 통비교할 연차·레벨 (최대 4개)", lvl_opts, default=def_lvl, max_selections=MAX_SECTIONS)

        query = build_guided_prompt(
            job_name=job_name,
            modes=modes,
            region_axes=region_axes,
            scale_axes=scale_axes,
            level_axes=level_axes,
            level=level,
            multi_jobs=multi_jobs,
            market_scope=market_scope,
        )
        with st.expander("자동 생성된 리서치 요청 프롬프트 확인", expanded=False):
            st.code(query, language="text")
    else:
        presets = load_presets()
        default_q = presets[1]["query"] if len(presets) > 1 else ""
        query = st.text_area("리서치 요청 프롬프트를 직접 입력하세요", value=default_q, height=90)

    quota_now = get_quota_status()
    col_btn1, col_btn2 = st.columns([1, 1])
    team_label = (
        "🚀 에이전트 팀 실행 (실시간 스트리밍)"
        if DISABLE_RATE_LIMIT
        else f"🚀 에이전트 팀 실행 (잔여 {quota_now['hour_left']}/{MAX_RUNS_PER_HOUR}회)"
    )
    both_label = (
        "⚖️ 팀 + 단일 에이전트 동시 비교 실행"
        if DISABLE_RATE_LIMIT
        else "⚖️ 팀 + 단일 동시 비교 (한도 2회 차감)"
    )
    run_team_btn = col_btn1.button(
        team_label,
        type="primary",
        use_container_width=True,
        disabled=(not DISABLE_RATE_LIMIT and (quota_now["hour_left"] < 1 or quota_now["day_left"] < 1)),
    )
    run_both_btn = col_btn2.button(
        both_label,
        use_container_width=True,
        disabled=(not DISABLE_RATE_LIMIT and (quota_now["hour_left"] < 2 or quota_now["day_left"] < 2)),
    )
    if not DISABLE_RATE_LIMIT and (quota_now["hour_left"] == 0 or quota_now["day_left"] == 0):
        st.info("외부 데모 API 비용 보호를 위해 실시간 실행 한도에 도달했습니다. 상단의 **'📊 단일 에이전트 비교 실험 결과'** 탭에서 전체 실행 결과를 바로 확인하실 수 있습니다.")

    if (run_team_btn or run_both_btn) and query.strip():
        cost = 2 if run_both_btn else 1
        allowed, err_msg = try_consume_quota(cost=cost)
        if not allowed:
            st.error(err_msg)
        else:
            final_state = None
            with st.status("🧭 LangGraph 오케스트레이터-워커 파이프라인 실행 중...", expanded=True) as status:
                for node_name, update, full_state in stream_team(
                    query.strip(),
                    search_budget=active_budget,
                    max_results=active_max_results,
                ):
                    for line in update.get("log", []):
                        st.write(line)
                    final_state = full_state
                status.update(label="✅ 에이전트 팀 파이프라인 완료!", state="complete", expanded=False)

            st.session_state["last_team_out"] = final_state
            st.session_state.pop("last_base_out", None)

            if run_both_btn and final_state:
                budget = max(1, final_state["metrics"]["total_searches"])
                with st.status(f"🤖 동일 검색 예산({budget}회)으로 단일 에이전트 실행 중...", expanded=True) as b_status:
                    base = run_baseline(query.strip(), search_budget=budget)
                    st.write(
                        f"단일 에이전트 완료 — 검색 {base['metrics']['total_searches']}회, "
                        f"{base['metrics']['total_sec']}s, 토큰 {base['metrics']['total_tokens']:,}"
                    )
                    b_status.update(label="✅ 단일 에이전트 비교 실행 완료!", state="complete", expanded=False)
                st.session_state["last_base_out"] = base

    if "last_team_out" in st.session_state:
        st.divider()
        render_team_result(st.session_state["last_team_out"])

        if "last_base_out" in st.session_state:
            st.divider()
            st.markdown('<div class="section-title">⚖️ 동일 예산 단일 에이전트 결과 비교</div>', unsafe_allow_html=True)
            bm = st.session_state["last_base_out"]["metrics"]
            tm = st.session_state["last_team_out"]["metrics"]
            st.dataframe(
                [
                    {
                        "구분": "에이전트 팀",
                        "시간(s)": tm["total_sec"],
                        "토큰": tm["total_tokens"],
                        "검색": tm["total_searches"],
                        "검증출처": tm["unique_verified_urls"],
                        "글로벌출처": tm["global_verified_urls"],
                        "미검증": tm["unverified_citations"],
                        "JD(/6)": score_jd_completeness(st.session_state["last_team_out"]["report"])["score"],
                    },
                    {
                        "구분": "단일 에이전트",
                        "시간(s)": bm["total_sec"],
                        "토큰": bm["total_tokens"],
                        "검색": bm["total_searches"],
                        "검증출처": bm["unique_verified_urls"],
                        "글로벌출처": bm["global_verified_urls"],
                        "미검증": bm["unverified_citations"],
                        "JD(/6)": score_jd_completeness(st.session_state["last_base_out"]["report"])["score"],
                    },
                ],
                use_container_width=True,
                hide_index=True,
            )
            with st.expander("단일 에이전트 최종 보고서 전문 보기"):
                st.markdown(st.session_state["last_base_out"]["report"])

# === VIEW 2: 저장된 비교 실험 결과 ===
else:
    if not COMPARISON_PATH.exists():
        st.info("아직 저장된 비교 실험 결과가 없습니다. 터미널에서 `python compare.py`를 실행하면 결과가 표시됩니다.")
    else:
        data = json.loads(COMPARISON_PATH.read_text(encoding="utf-8"))
        st.markdown(f'<div class="section-title">📊 입력 3종 × {data["runs_per_input"]}회 반복 비교 요약 (평균)</div>', unsafe_allow_html=True)

        st.markdown(render_bar_compare_html(data["results"]), unsafe_allow_html=True)

        summary_rows = []
        for r in data["results"]:
            ta = r["summary"]["team_avg"]
            ba = r["summary"]["baseline_avg"]
            summary_rows.append({
                "입력 ID": r["id"],
                "워커": int(ta["num_sections"]),
                "재작업": ta["num_retries"],
                "팀(s)": ta["total_sec"],
                "단일(s)": ba["total_sec"],
                "팀 토큰": int(ta["total_tokens"]),
                "단일 토큰": int(ba["total_tokens"]),
                "팀 출처": ta["unique_verified_urls"],
                "단일 출처": ba["unique_verified_urls"],
                "미검증": int(ta["unverified_citations"]),
                "JD(/6)": f"{ta['jd_score']:.0f}/{ba['jd_score']:.0f}",
            })
        st.dataframe(summary_rows, use_container_width=True, hide_index=True)

        ids = [r["id"] for r in data["results"]]
        q_id = st.query_params.get("id", "global_hrbp")
        default_sel_idx = ids.index(q_id) if q_id in ids else 0
        selected_id = st.selectbox(
            "상세 패턴(분할 · 병렬 타임라인 · 코드 점검 · 결과물 비교)을 확인할 입력 선택",
            options=ids,
            index=default_sel_idx,
            format_func=lambda x: next(f"{r['id']} — {r['type']}" for r in data["results"] if r["id"] == x),
        )
        sel = next(r for r in data["results"] if r["id"] == selected_id)
        run1 = sel["runs"][0]

        st.caption(f"**실행 요청**: {sel['query']}")
        team_md_path = OUTPUT_DIR / f"{selected_id}_team.md"
        base_md_path = OUTPUT_DIR / f"{selected_id}_baseline.md"
        team_run_view = {
            **run1["team"],
            "report": team_md_path.read_text(encoding="utf-8") if team_md_path.exists() else "",
        }
        render_team_result(team_run_view, show_report=False)

        st.markdown('<div class="section-title">⚖️ Run 1 최종 산출물 나란히 비교</div>', unsafe_allow_html=True)
        c_left, c_right = st.columns(2)
        with c_left:
            st.markdown("#### 🧭 에이전트 팀 산출물")
            if team_md_path.exists():
                st.markdown(team_md_path.read_text(encoding="utf-8"))
        with c_right:
            st.markdown("#### 🤖 단일 에이전트 산출물")
            if base_md_path.exists():
                st.markdown(base_md_path.read_text(encoding="utf-8"))
