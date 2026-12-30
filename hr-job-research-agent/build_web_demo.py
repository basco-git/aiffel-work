"""
외부 피어리뷰용 정적 인터랙티브 웹 데모(web/index.html) 생성 스크립트.
실제 compare.py 실행 결과(output/comparison_results.json 및 output/*.md)를
단일 HTML 파일에 번들링하여 GitHub Pages에서 API 키 없이 즉시 시연할 수 있게 만든다.
"""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "output"
WEB_DIR = PROJECT_DIR / "web"


def build_demo() -> Path:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    comp = json.loads((OUTPUT_DIR / "comparison_results.json").read_text(encoding="utf-8"))

    # 각 입력의 실제 마크다운 산출물(team / baseline)을 함께 번들링
    for item in comp["results"]:
        item_id = item["id"]
        team_md = OUTPUT_DIR / f"{item_id}_team.md"
        base_md = OUTPUT_DIR / f"{item_id}_baseline.md"
        item["team_report"] = team_md.read_text(encoding="utf-8") if team_md.exists() else ""
        item["baseline_report"] = base_md.read_text(encoding="utf-8") if base_md.exists() else ""

    data_json = json.dumps(comp, ensure_ascii=False).replace("</script>", "<\\/script>")

    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>글로벌 직무·역량 딥리서치 에이전트 팀 — 인터랙티브 데모</title>
  <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
  <style>
    :root {{
      --navy: #0F172A; --blue: #2563EB; --emerald: #059669;
      --amber: #D97706; --purple: #7C3AED; --rose: #DC2626;
      --bg: #F8FAFC; --card: #FFFFFF; --border: #E2E8F0; --muted: #64748B;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans KR", sans-serif;
      background: var(--bg); color: #1E293B; line-height: 1.55;
    }}
    .wrap {{ max-width: 1240px; margin: 0 auto; padding: 24px 20px 60px; }}
    .hero {{
      background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%);
      color: #FFF; padding: 26px 28px; border-radius: 16px; margin-bottom: 20px;
      box-shadow: 0 8px 24px rgba(15,23,42,0.12);
    }}
    .hero h1 {{ margin: 0 0 6px; font-size: 25px; font-weight: 800; letter-spacing: -0.4px; }}
    .hero p {{ margin: 0 0 14px; font-size: 14px; color: #CBD5E1; }}
    .pipe {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .pill {{
      background: rgba(255,255,255,0.13); border: 1px solid rgba(255,255,255,0.24);
      border-radius: 999px; padding: 5px 12px; font-size: 12px; font-weight: 600;
    }}
    .arrow {{ color: #93C5FD; font-weight: 700; }}
    .notice {{
      background: #EFF6FF; border: 1px solid #BFDBFE; color: #1E3A8A;
      border-radius: 10px; padding: 10px 14px; font-size: 13px; margin-bottom: 18px;
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
    }}
    .notice a {{ color: #1D4ED8; font-weight: 700; text-decoration: none; }}
    .sec-title {{
      font-size: 17px; font-weight: 800; color: var(--navy); margin: 24px 0 12px;
      padding-bottom: 6px; border-bottom: 2px solid var(--border);
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
    }}
    .selector-row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 16px; }}
    .sel-btn {{
      flex: 1; min-width: 220px; text-align: left; cursor: pointer;
      background: var(--card); border: 2px solid var(--border); border-radius: 12px;
      padding: 12px 14px; transition: all 0.15s;
    }}
    .sel-btn:hover {{ border-color: #93C5FD; }}
    .sel-btn.active {{ border-color: var(--blue); background: #EFF6FF; box-shadow: 0 2px 8px rgba(37,99,235,0.12); }}
    .sel-btn .t {{ font-size: 14px; font-weight: 700; color: var(--navy); }}
    .sel-btn .s {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 18px; }}
    .kpi {{
      background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
    }}
    .kpi .l {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
    .kpi .v {{ font-size: 24px; font-weight: 800; color: var(--navy); margin: 2px 0; }}
    .kpi .sub {{ font-size: 11.5px; color: var(--emerald); font-weight: 600; }}
    .plan-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; }}
    .plan-card {{
      background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 10px; padding: 13px;
    }}
    .plan-card .meta {{ font-size: 11px; font-weight: 700; color: #1D4ED8; }}
    .plan-card .title {{ font-size: 14px; font-weight: 700; color: var(--navy); margin: 4px 0 6px; }}
    .plan-card .brief {{ font-size: 12px; color: #334155; }}
    .gantt-box {{
      background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
    }}
    .gantt-legend {{
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;
      font-size: 12px; color: #475569; margin-bottom: 10px; gap: 8px;
    }}
    .gantt-ticks {{
      display: flex; align-items: center; font-size: 11px; color: #94A3B8; margin-bottom: 8px;
    }}
    .gantt-row {{ display: flex; align-items: center; margin-bottom: 8px; font-size: 13px; }}
    .g-left {{ width: 28%; padding-right: 10px; display: flex; align-items: center; gap: 6px; overflow: hidden; }}
    .g-mid {{ width: 58%; background: #F1F5F9; border-radius: 6px; height: 26px; position: relative; }}
    .g-bar {{
      position: absolute; height: 26px; border-radius: 6px; color: #FFF; font-size: 11px;
      font-weight: 600; line-height: 26px; padding-left: 8px; overflow: hidden; white-space: nowrap;
      transition: width 0.5s ease;
    }}
    .g-right {{ width: 14%; text-align: right; font-size: 11.5px; color: #475569; }}
    .badge-r1 {{ background: #EFF6FF; color: #1D4ED8; font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; flex-shrink: 0; }}
    .badge-r2 {{ background: #FEF2F2; color: #B91C1C; font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; flex-shrink: 0; }}
    .review-item {{ border-radius: 8px; padding: 10px 14px; margin-bottom: 8px; font-size: 13px; font-weight: 600; }}
    .pass {{ background: #ECFDF5; border: 1px solid #A7F3D0; color: #065F46; }}
    .fail {{ background: #FEF2F2; border: 1px solid #FECACA; color: #991B1B; }}
    details.worker-det {{
      background: var(--card); border: 1px solid var(--border); border-radius: 10px;
      padding: 10px 14px; margin-bottom: 8px;
    }}
    details.worker-det summary {{ cursor: pointer; font-weight: 700; font-size: 13px; color: var(--navy); }}
    .worker-body {{ margin-top: 10px; font-size: 13px; border-top: 1px solid var(--border); padding-top: 10px; }}
    .q-chip {{
      display: inline-block; background: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 6px;
      padding: 2px 8px; font-size: 11.5px; margin: 2px 4px 2px 0; font-family: monospace;
    }}
    .compare-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    @media (max-width: 900px) {{ .compare-grid {{ grid-template-columns: 1fr; }} }}
    .md-card {{
      background: var(--card); border: 1px solid var(--border); border-radius: 12px;
      padding: 18px 20px; overflow-x: auto; font-size: 13.5px;
    }}
    .md-card h2 {{ font-size: 15px; border-bottom: 1px solid var(--border); padding-bottom: 4px; margin-top: 16px; }}
    .md-card table {{ border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 12.5px; }}
    .md-card th, .md-card td {{ border: 1px solid var(--border); padding: 6px 8px; text-align: left; }}
    .md-card th {{ background: #F8FAFC; font-weight: 700; }}
    .summary-table {{ width: 100%; border-collapse: collapse; background: var(--card); border-radius: 12px; overflow: hidden; border: 1px solid var(--border); font-size: 13px; }}
    .summary-table th, .summary-table td {{ padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
    .summary-table th {{ background: #F8FAFC; color: #475569; font-weight: 700; font-size: 12px; }}
    .replay-btn {{
      background: var(--blue); color: #FFF; border: none; border-radius: 8px;
      padding: 7px 14px; font-size: 12.5px; font-weight: 700; cursor: pointer;
    }}
    .replay-btn:hover {{ background: #1D4ED8; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hero">
      <h1>🧭 글로벌 직무·역량 딥리서치 에이전트 팀</h1>
      <p>LangGraph 오케스트레이터-워커 패턴으로 글로벌 권역·기업규모별 직무를 병렬 조사하고, 코드 기반 품질 점검을 거쳐 공통 표준 직무기술표로 통합합니다.</p>
      <div class="pipe">
        <span class="pill">① 코디네이터 기획 (동적 분할)</span><span class="arrow">→</span>
        <span class="pill">② 워커 병렬 조사 (Send + Tavily)</span><span class="arrow">→</span>
        <span class="pill">③ 코드 품질 점검 (미달 시 1회 재작업)</span><span class="arrow">→</span>
        <span class="pill">④ 표준 직무기술표 종합 &amp; 출처 검증</span>
      </div>
    </div>

    <div class="notice">
      <span>🌐 <b>외부 피어리뷰용 인터랙티브 웹 데모</b> — 실제 LangGraph 3종 × 2회 비교 실행 데이터를 기반으로 작동 패턴을 그대로 시연합니다. (실시간 API 실행은 로컬 <code>streamlit run app.py</code> 지원)</span>
      <span>
        <a href="https://github.com/basco-git/aiffel-work/tree/main/hr-job-research-agent" target="_blank">GitHub 저장소</a> ·
        <a href="https://github.com/basco-git/aiffel-work/blob/main/hr-job-research-agent/REPORT.md" target="_blank">보고서(REPORT.md)</a>
      </span>
    </div>

    <div class="sec-title">📊 전체 비교 실험 요약 (입력 3종 × 2회 평균)</div>
    <div style="overflow-x:auto;">
      <table class="summary-table" id="summaryTable"></table>
    </div>

    <div class="sec-title">
      <span>🔍 입력 케이스 선택 (패턴 작동 확인)</span>
      <button class="replay-btn" id="replayBtn">▶ 병렬 타임라인 리플레이</button>
    </div>
    <div class="selector-row" id="selectorRow"></div>
    <div id="queryBanner" style="font-size:13.5px; color:#334155; background:#FFF; border:1px solid var(--border); border-radius:10px; padding:10px 14px; margin-bottom:14px;"></div>

    <div class="kpi-grid" id="kpiGrid"></div>

    <div class="sec-title">① 코디네이터 기획 — 동적 태스크 분할</div>
    <div id="rationaleBox" style="background:#EFF6FF; border-left:4px solid var(--blue); padding:10px 14px; border-radius:6px; font-size:13px; margin-bottom:12px;"></div>
    <div class="plan-grid" id="planGrid"></div>

    <div class="sec-title">② 워커 병렬 실행 타임라인 (Send 병렬 + R2 재작업)</div>
    <div class="gantt-box" id="ganttBox"></div>

    <div class="sec-title">③ 코드 기반 품질 점검 &amp; 핀포인트 재작업 판정</div>
    <div id="reviewBox"></div>

    <div class="sec-title">워커별 받은 지시 · 실행한 검색어 · 구조화 원고</div>
    <div id="workersBox"></div>

    <div class="sec-title">④ 최종 산출물 비교 — 에이전트 팀 vs 동일 예산 단일 에이전트 (Run 1)</div>
    <div class="compare-grid">
      <div class="md-card"><div style="font-weight:800; color:var(--blue); margin-bottom:8px;">🧭 에이전트 팀 (Orchestrator-Worker)</div><div id="teamReport"></div></div>
      <div class="md-card"><div style="font-weight:800; color:#475569; margin-bottom:8px;">🤖 단일 에이전트 (Baseline)</div><div id="baseReport"></div></div>
    </div>
  </div>

  <script>
    const DATA = {data_json};
    const COLORS = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DC2626"];
    let currentIdx = 1; // 기본: global_hrbp (4개 워커 + R2 재작업 가장 극적)

    function renderSummary() {{
      const head = `<thead><tr>
        <th>입력 ID</th><th>유형</th><th>워커</th><th>재작업</th>
        <th>팀 시간(s)</th><th>단일 시간(s)</th><th>팀 토큰</th><th>단일 토큰</th>
        <th>팀 출처</th><th>단일 출처</th><th>미검증</th><th>JD(/6)</th>
      </tr></thead>`;
      const rows = DATA.results.map(r => {{
        const t = r.summary.team_avg, b = r.summary.baseline_avg;
        return `<tr>
          <td><b>${{r.id}}</b></td><td>${{r.type}}</td><td>${{t.num_sections}}명</td><td>${{t.num_retries}}회</td>
          <td>${{t.total_sec}}</td><td>${{b.total_sec}}</td>
          <td>${{Math.round(t.total_tokens).toLocaleString()}}</td><td>${{Math.round(b.total_tokens).toLocaleString()}}</td>
          <td>${{t.unique_verified_urls}}</td><td>${{b.unique_verified_urls}}</td>
          <td>${{t.unverified_citations}}</td><td>${{t.jd_score}} / ${{b.jd_score}}</td>
        </tr>`;
      }}).join("");
      document.getElementById("summaryTable").innerHTML = head + "<tbody>" + rows + "</tbody>";
    }}

    function renderSelectors() {{
      const el = document.getElementById("selectorRow");
      el.innerHTML = DATA.results.map((r, i) => `
        <button class="sel-btn ${{i === currentIdx ? 'active' : ''}}" onclick="selectCase(${{i}})">
          <div class="t">${{r.id}}</div>
          <div class="s">${{r.type}} · 워커 ${{Math.round(r.summary.team_avg.num_sections)}}명</div>
        </button>
      `).join("");
    }}

    function renderGantt(drafts, totalSec, animate = false) {{
      const maxT = Math.max(totalSec, ...drafts.map(d => d.ended_at || 0), 1);
      const ticks = [0, maxT*0.25, maxT*0.5, maxT*0.75, maxT].map(v => `<span>${{v.toFixed(1)}}s</span>`).join("");
      const rows = drafts.map((d, idx) => {{
        const s = d.started_at || 0, e = d.ended_at || (s + (d.duration_sec || 1));
        const dur = d.duration_sec || (e - s);
        const left = Math.min(96, (s / maxT) * 100);
        const width = Math.max(4, ((e - s) / maxT) * 100);
        const color = COLORS[d.idx % COLORS.length];
        const isR2 = d.round > 1;
        const border = isR2 ? "2px dashed #0F172A" : "none";
        const tokK = ((d.tokens?.total_tokens || 0) / 1000).toFixed(1);
        return `
          <div class="gantt-row">
            <div class="g-left">
              <span class="${{isR2 ? 'badge-r2' : 'badge-r1'}}">R${{d.round}}</span>
              <span style="font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${{d.title}}">${{d.title}}</span>
            </div>
            <div class="g-mid">
              <div class="g-bar" data-w="${{width.toFixed(1)}}%" style="left:${{left.toFixed(1)}}%; width:${{animate ? '0%' : width.toFixed(1) + '%'}}; background:${{color}}; border:${{border}};">
                ${{s.toFixed(1)}}s ~ ${{e.toFixed(1)}}s (${{dur.toFixed(1)}}s)
              </div>
            </div>
            <div class="g-right">${{(d.queries||[]).length}}회 · ${{tokK}}k</div>
          </div>`;
      }}).join("");

      document.getElementById("ganttBox").innerHTML = `
        <div class="gantt-legend">
          <span>전체 소요 시간: <b>${{totalSec.toFixed(1)}}s</b></span>
          <span>🟦 R1 병렬 조사 &nbsp;&nbsp; 🟦(점선) R2 코드 점검 재작업</span>
        </div>
        <div class="gantt-ticks">
          <div style="width:28%;">워커 (라운드)</div>
          <div style="width:58%; display:flex; justify-content:space-between;">${{ticks}}</div>
          <div style="width:14%; text-align:right;">검색 · 토큰</div>
        </div>
        ${{rows}}`;

      if (animate) {{
        requestAnimationFrame(() => {{
          setTimeout(() => {{
            document.querySelectorAll(".g-bar").forEach(bar => {{ bar.style.width = bar.dataset.w; }});
          }}, 60);
        }});
      }}
    }}

    function selectCase(idx, animate = false) {{
      currentIdx = idx;
      renderSelectors();
      const item = DATA.results[idx];
      const run1 = item.runs[0].team;
      const m = run1.metrics;

      document.getElementById("queryBanner").innerHTML = `<b>입력 요청:</b> ${{item.query}}`;

      document.getElementById("kpiGrid").innerHTML = [
        ["분할 워커 수", `${{m.num_sections}}명`, "동적 태스크 분할"],
        ["코드 점검 재작업", `${{m.num_retries}}회`, "상한 1회 제한"],
        ["총 웹 검색", `${{m.total_searches}}회`, "워커당 ≤ 4회"],
        ["총 소요 시간", `${{m.total_sec}}s`, `총 ${{m.total_tokens.toLocaleString()}} tok`],
        ["검증된 출처", `${{m.unique_verified_urls}}개`, `글로벌 ${{m.global_verified_urls}}개 · 미검증 ${{m.unverified_citations}}건`],
      ].map(([l, v, s]) => `<div class="kpi"><div class="l">${{l}}</div><div class="v">${{v}}</div><div class="sub">${{s}}</div></div>`).join("");

      document.getElementById("rationaleBox").innerHTML = `<b>코디네이터 분할 판단 근거:</b> ${{run1.plan_rationale}}`;
      document.getElementById("planGrid").innerHTML = run1.plan.map((s, i) => `
        <div class="plan-card">
          <div class="meta">WORKER #${{i + 1}} · ${{s.scope_type}} · lang=${{s.search_lang}}</div>
          <div class="title">${{s.title}}</div>
          <div class="brief">${{s.brief}}</div>
        </div>
      `).join("");

      renderGantt(run1.drafts, m.total_sec, animate);

      document.getElementById("reviewBox").innerHTML = run1.review_reports.map(rep => `
        <div style="font-size:13px; font-weight:700; margin:8px 0 6px;">Round ${{rep.round}} 코드 점검 결과</div>
        ${{rep.items.map(it => it.passed
          ? `<div class="review-item pass">✅ PASS — [${{it.idx + 1}}] ${{it.title}} (필수 6개 항목 · 출처 검증 통과)</div>`
          : `<div class="review-item fail">🔄 RETRY/FAIL — [${{it.idx + 1}}] ${{it.title}} | 사유: ${{it.issues.join(", ")}}</div>`
        ).join("")}}
      `).join("");

      document.getElementById("workersBox").innerHTML = run1.drafts.map(d => `
        <details class="worker-det">
          <summary>[R${{d.round}}] Worker #${{d.idx + 1}}: ${{d.title}} — ${{d.duration_sec}}s | 검색 ${{d.queries.length}}회 | 토큰 ${{d.tokens.total_tokens.toLocaleString()}}</summary>
          <div class="worker-body">
            <div><b>받은 지시:</b> ${{d.brief}}</div>
            ${{d.feedback_received ? `<div style="color:#B91C1C; margin-top:4px;"><b>1차 코드 점검 보완 지시:</b> ${{d.feedback_received}}</div>` : ""}}
            <div style="margin:8px 0;"><b>실행한 검색어:</b> ${{d.queries.map(q => `<span class="q-chip">${{q}}</span>`).join("")}}</div>
            <pre style="white-space:pre-wrap; background:#F8FAFC; padding:10px; border-radius:8px; font-size:12px; border:1px solid var(--border);">${{d.body}}</pre>
          </div>
        </details>
      `).join("");

      document.getElementById("teamReport").innerHTML = marked.parse(item.team_report || "");
      document.getElementById("baseReport").innerHTML = marked.parse(item.baseline_report || "");
    }}

    document.getElementById("replayBtn").addEventListener("click", () => selectCase(currentIdx, true));
    renderSummary();
    selectCase(1, true);
  </script>
</body>
</html>
"""
    out_path = WEB_DIR / "index.html"
    out_path.write_text(html, encoding="utf-8")
    print(f"Built external web demo: {out_path} ({out_path.stat().st_size:,} bytes)")
    return out_path


if __name__ == "__main__":
    build_demo()
