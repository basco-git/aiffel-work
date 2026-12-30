"""
글로벌·산업별 직무 딥리서치 에이전트 팀 — 데모 화면 (Streamlit)

실행 방법:
  streamlit run app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from baseline import run_baseline
from compare import OUTPUT_DIR, score_jd_completeness
from graph import LEAD_MODEL, MAX_ROUNDS, MAX_SECTIONS, PROJECT_DIR, SEARCH_BUDGET, WORKER_MODEL, run_team

INPUTS_PATH = PROJECT_DIR / "data" / "inputs.json"
COMPARISON_PATH = OUTPUT_DIR / "comparison_results.json"

st.set_page_config(
    page_title="글로벌 HR 직무 딥리서치 에이전트 팀",
    page_icon="🧭",
    layout="wide",
)


def load_presets() -> list[dict]:
    if INPUTS_PATH.exists():
        return json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    return []


def render_timeline_html(drafts: list[dict], total_sec: float) -> str:
    """워커별 병렬 실행 시간 막대(간트 차트)를 HTML로 렌더링한다."""
    max_t = max([total_sec] + [d.get("ended_at", 0) for d in drafts] + [1.0])
    rows = []
    colors = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DC2626"]
    for d in drafts:
        start = d.get("started_at", 0.0)
        end = d.get("ended_at", start + d.get("duration_sec", 1.0))
        dur = d.get("duration_sec", round(end - start, 2))
        left_pct = min(98.0, (start / max_t) * 100)
        width_pct = max(2.5, ((end - start) / max_t) * 100)
        color = colors[d["idx"] % len(colors)]
        r_badge = f"R{d['round']}"
        border = "2px dashed #111827" if d["round"] > 1 else "none"
        label = f"[{r_badge}] {d['title']}"
        rows.append(
            f'<div style="display:flex;align-items:center;margin-bottom:8px;font-size:13px;">'
            f'<div style="width:28%;padding-right:10px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="{label}">{label}</div>'
            f'<div style="width:60%;background:#F3F4F6;border-radius:6px;height:24px;position:relative;">'
            f'<div style="position:absolute;left:{left_pct:.1f}%;width:{width_pct:.1f}%;height:24px;background:{color};border-radius:6px;border:{border};color:white;font-size:11px;line-height:24px;padding-left:6px;overflow:hidden;white-space:nowrap;">{start:.1f}s ~ {end:.1f}s ({dur:.1f}s)</div>'
            f'</div>'
            f'<div style="width:12%;text-align:right;color:#4B5563;font-size:12px;">검색 {len(d.get("queries", []))}회</div>'
            f'</div>'
        )
    return (
        f'<div style="border:1px solid #E5E7EB;border-radius:10px;padding:14px 16px;background:white;">'
        f'<div style="font-size:12px;color:#6B7280;margin-bottom:10px;">전체 소요 시간: <b>{total_sec:.1f}s</b> (점선 테두리는 코드 점검 후 재작업 R2 워커)</div>'
        f'{"".join(rows)}'
        f'</div>'
    )


def render_team_result(out: dict, show_report: bool = True) -> None:
    """에이전트 팀 실행 결과(4단계 패턴 전체)를 시각화한다."""
    metrics = out.get("metrics", {})

    # 상단 KPI 카드
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("분할 워커 수", f"{metrics.get('num_sections', len(out.get('plan', [])))}개")
    c2.metric("재작업(Retry)", f"{metrics.get('num_retries', 0)}회")
    c3.metric("총 검색 횟수", f"{metrics.get('total_searches', 0)}회")
    c4.metric("총 소요 시간", f"{metrics.get('total_sec', 0):.1f}s")
    c5.metric(
        "검증 출처",
        f"{metrics.get('unique_verified_urls', 0)}개",
        delta=f"글로벌 {metrics.get('global_verified_urls', 0)}개",
    )

    # ① 기획 단계
    st.subheader("① 코디네이터 기획 — 동적 태스크 분할")
    if out.get("plan_rationale"):
        st.info(f"**분할 판단 근거**: {out['plan_rationale']}")

    plan = out.get("plan", [])
    if plan:
        cols = st.columns(min(len(plan), 4))
        for i, sec in enumerate(plan):
            with cols[i % len(cols)]:
                st.markdown(
                    f"""
                    <div style="border:1px solid #DBEAFE; background:#EFF6FF; border-radius:8px; padding:12px; height:100%;">
                      <div style="font-size:11px; color:#1D4ED8; font-weight:700;">
                        WORKER #{i + 1} · {sec.get('scope_type', '')} · lang={sec.get('search_lang', '')}
                      </div>
                      <div style="font-size:14px; font-weight:700; margin:4px 0 6px 0; color:#111827;">
                        {sec['title']}
                      </div>
                      <div style="font-size:12px; color:#374151;">
                        {sec['brief']}
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # ② 워커 병렬 실행 타임라인 & 상세 결과
    st.subheader("② 워커 병렬 실행 — 타임라인 & 조사 원고")
    drafts = out.get("drafts", [])
    if drafts:
        st.markdown(
            render_timeline_html(drafts, metrics.get("total_sec", 1.0)),
            unsafe_allow_html=True,
        )
        st.write("")
        for d in drafts:
            title = (
                f"[Round {d['round']}] Worker #{d['idx'] + 1}: {d['title']} "
                f"— {d['duration_sec']:.1f}s | 검색 {len(d['queries'])}회 | "
                f"토큰 {d['tokens']['total_tokens']:,} | 출처 {len(set(d['cited']) & set(d['found']))}건"
            )
            with st.expander(title, expanded=False):
                st.markdown(f"**받은 지시**: {d['brief']}")
                if d.get("feedback_received"):
                    st.warning(f"**1차 코드 점검 보완 지시**: {d['feedback_received']}")
                st.markdown("**실행한 검색어**: " + (" / ".join(f"`{q}`" for q in d["queries"]) or "없음"))
                st.markdown("**구조화 조사 원고**:")
                st.markdown(d["body"])

    # ③ 코드 기반 점검
    st.subheader("③ 코드 기반 품질 점검 & 재작업 판정")
    for rep in out.get("review_reports", []):
        st.markdown(f"**Round {rep['round']} 점검 결과**")
        for item in rep.get("items", []):
            if item["passed"]:
                st.success(f"PASS — [{item['idx'] + 1}] {item['title']} (필수 항목·출처 검증 통과)")
            else:
                st.error(
                    f"RETRY/FAIL — [{item['idx'] + 1}] {item['title']} | 사유: {', '.join(item['issues'])}"
                )

    # ④ 최종 종합 결과물
    if show_report and out.get("report"):
        st.subheader("④ 최종 산출물 — 공통 기준 표준 직무기술표")
        st.markdown(out["report"])
        st.download_button(
            label="표준 직무기술표 Markdown 다운로드",
            data=out["report"],
            file_name="standardized_jd_report.md",
            mime="text/markdown",
        )


# ---------------------------------------------------------------------------
# 메인 레이아웃
# ---------------------------------------------------------------------------

st.title("🧭 글로벌 HR 직무 딥리서치 에이전트 팀")
st.caption(
    f"LangGraph 오케스트레이터-워커 패턴 데모 | 코디네이터: `{LEAD_MODEL}` · 워커: `{WORKER_MODEL}` "
    f"| 코드 상한: 워커 최대 {MAX_SECTIONS}명 · 검색 최대 {SEARCH_BUDGET}회/워커 · 재작업 최대 {MAX_ROUNDS - 1}회"
)

view_options = ["실시간 패턴 데모", "단일 에이전트 비교 실험 결과"]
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
    presets = load_presets()
    st.markdown("#### 1) 테스트 프리셋 선택 또는 직접 입력")
    if presets:
        pcols = st.columns(len(presets))
        for idx, p in enumerate(presets):
            if pcols[idx].button(f"{p['type']}", key=f"preset_{idx}", use_container_width=True):
                st.session_state["query_input"] = p["query"]

    default_q = st.session_state.get(
        "query_input",
        presets[1]["query"] if len(presets) > 1 else "",
    )
    query = st.text_area("직무 딥리서치 요청을 입력하세요", value=default_q, height=90)

    col_btn1, col_btn2 = st.columns([1, 1])
    run_team_btn = col_btn1.button("🚀 에이전트 팀 실행", type="primary", use_container_width=True)
    run_both_btn = col_btn2.button("⚖️ 팀 + 단일 에이전트 동시 비교 실행", use_container_width=True)

    if run_team_btn and query.strip():
        with st.spinner("코디네이터가 태스크를 분할하고 워커들이 병렬 조사 중입니다..."):
            out = run_team(query.strip())
        st.session_state["last_team_out"] = out
        st.session_state.pop("last_base_out", None)

    if run_both_btn and query.strip():
        with st.spinner("1/2 에이전트 팀 병렬 실행 중..."):
            out = run_team(query.strip())
        budget = max(1, out["metrics"]["total_searches"])
        with st.spinner(f"2/2 동일 검색 예산({budget}회)으로 단일 에이전트 실행 중..."):
            base = run_baseline(query.strip(), search_budget=budget)
        st.session_state["last_team_out"] = out
        st.session_state["last_base_out"] = base

    if "last_team_out" in st.session_state:
        st.divider()
        render_team_result(st.session_state["last_team_out"])

        if "last_base_out" in st.session_state:
            st.divider()
            st.subheader("⚖️ 동일 예산 단일 에이전트 결과 비교")
            bm = st.session_state["last_base_out"]["metrics"]
            tm = st.session_state["last_team_out"]["metrics"]
            st.table(
                [
                    {
                        "구분": "에이전트 팀 (Orchestrator-Worker)",
                        "소요 시간(s)": tm["total_sec"],
                        "총 토큰": tm["total_tokens"],
                        "검색 횟수": tm["total_searches"],
                        "고유 검증 출처": tm["unique_verified_urls"],
                        "글로벌 출처": tm["global_verified_urls"],
                        "미검증 출처": tm["unverified_citations"],
                        "JD 완결성(/6)": score_jd_completeness(st.session_state["last_team_out"]["report"])["score"],
                    },
                    {
                        "구분": "단일 에이전트 (Baseline)",
                        "소요 시간(s)": bm["total_sec"],
                        "총 토큰": bm["total_tokens"],
                        "검색 횟수": bm["total_searches"],
                        "고유 검증 출처": bm["unique_verified_urls"],
                        "글로벌 출처": bm["global_verified_urls"],
                        "미검증 출처": bm["unverified_citations"],
                        "JD 완결성(/6)": score_jd_completeness(st.session_state["last_base_out"]["report"])["score"],
                    },
                ]
            )
            with st.expander("단일 에이전트 최종 보고서 전문 보기"):
                st.markdown(st.session_state["last_base_out"]["report"])

# === VIEW 2: 저장된 비교 실험 결과 ===
else:
    if not COMPARISON_PATH.exists():
        st.info("아직 저장된 비교 실험 결과가 없습니다. 터미널에서 `python compare.py`를 실행하면 결과가 표시됩니다.")
    else:
        data = json.loads(COMPARISON_PATH.read_text(encoding="utf-8"))
        st.markdown(f"#### 입력 3종 × {data['runs_per_input']}회 반복 비교 결과 (평균)")

        summary_rows = []
        for r in data["results"]:
            ta = r["summary"]["team_avg"]
            ba = r["summary"]["baseline_avg"]
            summary_rows.append({
                "입력 ID": r["id"],
                "유형": r["type"],
                "팀 워커수": ta["num_sections"],
                "팀 시간(s)": ta["total_sec"],
                "단일 시간(s)": ba["total_sec"],
                "팀 토큰": int(ta["total_tokens"]),
                "단일 토큰": int(ba["total_tokens"]),
                "팀 검증출처": ta["unique_verified_urls"],
                "단일 검증출처": ba["unique_verified_urls"],
                "팀 글로벌출처": ta["global_verified_urls"],
                "단일 글로벌출처": ba["global_verified_urls"],
                "팀 JD점수(/6)": ta["jd_score"],
                "단일 JD점수(/6)": ba["jd_score"],
            })
        st.dataframe(summary_rows, use_container_width=True)

        ids = [r["id"] for r in data["results"]]
        q_id = st.query_params.get("id", "global_hrbp")
        default_sel_idx = ids.index(q_id) if q_id in ids else 0
        selected_id = st.selectbox(
            "상세 패턴(분할·병렬 타임라인·결과물)을 확인할 입력 선택",
            options=ids,
            index=default_sel_idx,
            format_func=lambda x: next(f"{r['id']} — {r['type']}" for r in data["results"] if r["id"] == x),
        )
        sel = next(r for r in data["results"] if r["id"] == selected_id)
        run1 = sel["runs"][0]

        st.markdown(f"**요청**: {sel['query']}")
        team_md_path = OUTPUT_DIR / f"{selected_id}_team.md"
        base_md_path = OUTPUT_DIR / f"{selected_id}_baseline.md"
        team_run_view = {
            **run1["team"],
            "report": team_md_path.read_text(encoding="utf-8") if team_md_path.exists() else "",
        }
        render_team_result(team_run_view, show_report=False)

        c_left, c_right = st.columns(2)
        with c_left:
            st.markdown("### 🧭 에이전트 팀 산출물 (Run 1)")
            if team_md_path.exists():
                st.markdown(team_md_path.read_text(encoding="utf-8"))
        with c_right:
            st.markdown("### 🤖 단일 에이전트 산출물 (Run 1)")
            if base_md_path.exists():
                st.markdown(base_md_path.read_text(encoding="utf-8"))
