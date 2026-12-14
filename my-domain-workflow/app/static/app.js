"use strict";
// 퇴사 처리 에이전트 화면. 응답 키 이름은 docs/api-contract.md 기준.

const TERMINAL = ["done", "rejected", "failed", "limit_exceeded"];
const STATUS_LABEL = {
  running: "실행 중", applying: "반영 중", waiting_input: "질문 대기", waiting_approval: "승인 대기", paused: "일시 중단",
  done: "완료", rejected: "반려", failed: "실패", limit_exceeded: "한도 초과",
};
const ATTN_STEPS = ["answer_conflict", "rebuild_after_edit", "limit_exceeded", "llm_error"];
const LOSS_CODES = ["11", "12", "22", "23", "26-1", "26-2", "26-3", "31", "32", "41", "42"];
const KIND_LABEL = { llm: "LLM", tool: "도구", human: "사람", system: "시스템" };
const LS_KEY = "offboarding.settings.v1";

const $view = document.getElementById("view");
let apiKey = ""; // 키는 메모리에만 둔다(저장 안 함)
let pollTimer = null;
let health = null;

// ---------- 공통 ----------
function esc(v) {
  return String(v === null || v === undefined ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function fmtMs(ms) {
  if (ms === null || ms === undefined) return "-";
  return ms >= 1000 ? (ms / 1000).toFixed(1) + "초" : Math.round(ms) + "ms";
}
function fmtCost(c) { return "$" + Number(c || 0).toFixed(4); }
function fmtTime(t) {
  if (!t) return "-";
  const d = new Date(t);
  return isNaN(d) ? String(t) : d.toLocaleString("ko-KR", { hour12: false });
}
function pretty(o) { try { return JSON.stringify(o, null, 2); } catch (e) { return String(o); } }
function badge(status) {
  return `<span class="badge ${esc(status)}">${esc(STATUS_LABEL[status] || status)}</span>`;
}
async function api(path, opts) {
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new Error("서버에 연결하지 못했습니다. (" + path + ")");
  }
  if (!res.ok) {
    let msg = "";
    try { const j = await res.json(); msg = j.detail || j.message || ""; if (typeof msg !== "string") msg = pretty(msg); } catch (e) { /* 본문 없음 */ }
    throw new Error(`요청이 실패했습니다. (${res.status}${msg ? ": " + msg : ""})`);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("json") ? res.json() : res.text();
}
function postJson(path, body) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
}
function errBox(msg) { return `<p class="error">${esc(msg)}</p>`; }
function stopPoll() { if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; } }

// ---------- 연결 설정 ----------
function loadSettings() {
  try { return JSON.parse(localStorage.getItem(LS_KEY) || "{}") || {}; } catch (e) { return {}; }
}
function validBaseUrl(u) {
  if (!u) return true;
  let url;
  try { url = new URL(u); } catch (e) { return false; }
  if (url.protocol === "https:") return true;
  return url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
}
function currentSettings() {
  const s = loadSettings();
  const out = {};
  if (s.provider) out.provider = s.provider;
  if (s.base_url) out.base_url = s.base_url;
  if (s.model) out.model = s.model;
  if (s.tool_desc) out.tool_desc = s.tool_desc;
  if (s.review) out.review = true;
  if (apiKey) out.api_key = apiKey;
  return out;
}
const dlg = document.getElementById("dlg-settings");
function keyStateText() {
  return apiKey ? "키가 이 탭의 메모리에 있습니다. 저장되지 않습니다." : "서버 기본값 사용";
}
function openSettings() {
  const s = loadSettings();
  document.getElementById("set-provider").value = s.provider || "";
  document.getElementById("set-base-url").value = s.base_url || "";
  document.getElementById("set-api-key").value = "";
  document.getElementById("set-model").value = s.model || "";
  document.getElementById("set-tool-desc").value = s.tool_desc || "";
  document.getElementById("set-review").checked = !!s.review;
  document.getElementById("key-state").textContent = keyStateText();
  const e = document.getElementById("set-error"); e.hidden = true;
  if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
}
function closeSettings() { if (dlg.close) dlg.close(); else dlg.removeAttribute("open"); }
document.getElementById("btn-settings").addEventListener("click", openSettings);
document.getElementById("set-cancel").addEventListener("click", closeSettings);
document.getElementById("set-clear-key").addEventListener("click", () => {
  apiKey = "";
  document.getElementById("set-api-key").value = "";
  document.getElementById("key-state").textContent = keyStateText();
  renderConn();
});
document.getElementById("set-save").addEventListener("click", () => {
  const baseUrl = document.getElementById("set-base-url").value.trim();
  const err = document.getElementById("set-error");
  if (!validBaseUrl(baseUrl)) {
    err.textContent = "원격 주소는 https만 허용합니다. http는 localhost만 쓸 수 있습니다.";
    err.hidden = false;
    return;
  }
  const typedKey = document.getElementById("set-api-key").value.trim();
  if (typedKey) apiKey = typedKey; // 비워 두면 기존 메모리 값 유지
  localStorage.setItem(LS_KEY, JSON.stringify({
    provider: document.getElementById("set-provider").value,
    base_url: baseUrl,
    model: document.getElementById("set-model").value.trim(),
    tool_desc: document.getElementById("set-tool-desc").value,
    review: document.getElementById("set-review").checked,
  }));
  closeSettings();
  renderConn();
});

async function loadHealth() {
  try { health = await api("/api/health"); } catch (e) { health = { error: e.message }; }
  renderConn();
}
function renderConn() {
  const el = document.getElementById("conn-status");
  const s = loadSettings();
  if (!health) { el.textContent = "연결 확인 중입니다"; return; }
  if (health.error) { el.textContent = "서버 연결 실패: " + health.error; el.className = "conn-text bad"; return; }
  el.className = "conn-text";
  const keyText = apiKey ? "직접 입력한 키" : "서버 기본값 사용";
  const provider = s.provider || health.provider || "-";
  const model = s.model || health.model || "-";
  el.textContent = `서버 ${provider} · 모델 ${model} · 키: ${keyText}` + (s.review ? " · 검토 단계 켬" : "");
}

// ---------- 마크다운(간단) ----------
function inlineMd(s) {
  let t = esc(s);
  t = t.replace(/`([^`]+)`/g, "<code>$1</code>");
  t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  return t;
}
function splitRow(line) {
  let t = line.trim();
  if (t.startsWith("|")) t = t.slice(1);
  if (t.endsWith("|")) t = t.slice(0, -1);
  return t.split("|").map((c) => c.trim());
}
function renderMarkdown(src) {
  const lines = String(src).replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m = line.match(/^(#{1,4})\s+(.*)$/);
    if (m) { out.push(`<h${m[1].length}>${inlineMd(m[2])}</h${m[1].length}>`); i++; continue; }
    if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(splitRow(lines[i])); i++; }
      out.push('<div class="table-wrap"><table><thead><tr>' + head.map((h) => `<th>${inlineMd(h)}</th>`).join("") +
        "</tr></thead><tbody>" + rows.map((r) => "<tr>" + r.map((c) => `<td>${inlineMd(c)}</td>`).join("") + "</tr>").join("") +
        "</tbody></table></div>");
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, "")); i++;
      }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>` + items.map((x) => `<li>${inlineMd(x)}</li>`).join("") + `</${tag}>`);
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\s*([-*]|\d+\.)\s+)/.test(lines[i]) && !lines[i].trim().startsWith("|")) {
      para.push(lines[i]); i++;
    }
    if (!para.length) { para.push(lines[i]); i++; }
    out.push(`<p>${para.map(inlineMd).join("<br>")}</p>`);
  }
  return out.join("\n");
}

// ---------- 라우터 ----------
function route() {
  stopPoll();
  const h = location.hash || "#/new";
  document.querySelectorAll("nav a").forEach((a) => {
    a.classList.toggle("active", (h.startsWith("#/runs") && a.dataset.nav === "runs") || (h.startsWith("#/new") && a.dataset.nav === "new"));
  });
  let m;
  if ((m = h.match(/^#\/runs\/([^/]+)$/))) return viewDetail(decodeURIComponent(m[1]));
  if (h === "#/runs") return viewList();
  return viewNew();
}
window.addEventListener("hashchange", route);

// ---------- 새 요청 ----------
async function viewNew() {
  $view.innerHTML = `<section class="card">
    <h2>새 요청</h2>
    <p class="hint">예시를 누르면 요청 입력란이 채워집니다. 가상 직원 데이터만 사용합니다.</p>
    <div id="examples" class="examples"><span class="hint">예시를 불러오는 중입니다</span></div>
    <label>요청 내용<textarea id="req-text" placeholder="예) 김민수 사번 E1001 2026-12-10 자진퇴사 처리해 주세요"></textarea></label>
    <div class="row">
      <label>기준일<input id="ref-date" type="date" value="2026-12-14"></label>
      <button id="btn-run" class="primary" type="button">실행</button>
    </div>
    <div id="new-msg"></div>
  </section>`;
  const msg = document.getElementById("new-msg");
  document.getElementById("btn-run").addEventListener("click", async (ev) => {
    const text = document.getElementById("req-text").value.trim();
    const refDate = document.getElementById("ref-date").value;
    if (!text) { msg.innerHTML = errBox("요청 내용을 입력해 주십시오."); return; }
    const body = { request_text: text };
    if (refDate) body.ref_date = refDate;
    const st = currentSettings();
    if (Object.keys(st).length) body.settings = st;
    ev.target.disabled = true;
    msg.innerHTML = '<p class="hint">실행을 시작하는 중입니다</p>';
    try {
      const r = await postJson("/api/runs", body);
      location.hash = "#/runs/" + encodeURIComponent(r.run_id);
    } catch (e) {
      msg.innerHTML = errBox(e.message);
      ev.target.disabled = false;
    }
  });
  const box = document.getElementById("examples");
  try {
    const list = await api("/api/examples");
    if (!Array.isArray(list) || !list.length) { box.innerHTML = '<span class="hint">등록된 예시가 없습니다.</span>'; return; }
    box.innerHTML = list.map((x, k) =>
      `<button type="button" class="example" data-k="${k}"><strong>${esc(x.title)}</strong><span>${esc(x.request_text)}</span></button>`).join("");
    box.querySelectorAll(".example").forEach((b) => b.addEventListener("click", () => {
      document.getElementById("req-text").value = list[Number(b.dataset.k)].request_text;
      box.querySelectorAll(".example").forEach((o) => o.classList.remove("sel"));
      b.classList.add("sel");
    }));
  } catch (e) {
    box.innerHTML = errBox("예시를 불러오지 못했습니다. " + e.message);
  }
}

// ---------- 실행 목록 ----------
async function viewList() {
  $view.innerHTML = '<section class="card"><h2>실행 목록</h2><div id="list-body"><span class="hint">불러오는 중입니다</span></div></section>';
  const body = document.getElementById("list-body");
  try {
    const rows = await api("/api/runs");
    if (!rows.length) { body.innerHTML = '<p class="hint">아직 실행 기록이 없습니다.</p>'; return; }
    body.innerHTML = '<div class="table-wrap"><table><thead><tr><th>시작 시각</th><th>제목</th><th>상태</th><th class="num">시간</th><th class="num">토큰</th><th class="num">비용</th><th class="num">LLM 호출</th></tr></thead><tbody>' +
      rows.map((r) => `<tr class="clickable" data-id="${esc(r.run_id)}"><td>${esc(fmtTime(r.created_at))}</td><td>${esc(r.title)}</td><td>${badge(r.status)}</td><td class="num">${esc(fmtMs(r.duration_ms))}</td><td class="num">${esc(r.tokens)}</td><td class="num">${esc(fmtCost(r.cost_usd))}</td><td class="num">${esc(r.llm_calls)}</td></tr>`).join("") +
      "</tbody></table></div>";
    body.querySelectorAll("tr.clickable").forEach((tr) => tr.addEventListener("click", () => { location.hash = "#/runs/" + encodeURIComponent(tr.dataset.id); }));
  } catch (e) {
    body.innerHTML = errBox("실행 목록을 불러오지 못했습니다. " + e.message);
  }
}

// ---------- 실행 상세 ----------
async function viewDetail(runId) {
  const st = { openSteps: new Set(), doc: null, docCache: {}, docErr: "", hr: null, hrErr: "", hrLoading: false, awaitEdit: false, notice: "", rejecting: false, last: "", data: null, actionErr: "" };
  $view.innerHTML = '<section class="card"><span class="hint">불러오는 중입니다</span></section>';

  async function tick() {
    let data;
    try {
      data = await api("/api/runs/" + encodeURIComponent(runId));
    } catch (e) {
      if (!st.data) { $view.innerHTML = `<section class="card"><h2>실행 상세</h2>${errBox("실행 정보를 불러오지 못했습니다. " + e.message)}<a href="#/runs">목록으로</a></section>`; return; }
      st.actionErr = e.message; paint(); schedule(); return;
    }
    const sig = JSON.stringify(data);
    if (sig !== st.last) { st.last = sig; st.data = data;
      if (st.awaitEdit && data.run.status === "waiting_approval") { st.awaitEdit = false; st.notice = "수정한 값으로 다시 계산했습니다. 새 미리보기를 확인하고 다시 승인해 주십시오."; } if (!TERMINAL.includes(data.run.status)) st.hr = null; paint(); }
    if (data.run.status === "done" && !st.hr && !st.hrLoading && !st.hrErr) loadHr();
    schedule();
  }
  function schedule() {
    const s = st.data && st.data.run.status;
    if (!s || !TERMINAL.includes(s)) pollTimer = setTimeout(tick, 2000);
  }
  function employeeId(d) {
    const pv = d.pending && d.pending.preview;
    if (pv && pv.employee_id) return pv.employee_id;
    const apply = (d.steps || []).filter((s) => s.name === "apply_hr_update").pop();
    if (apply && apply.input && apply.input.employee_id) return apply.input.employee_id;
    return null;
  }
  async function loadHr() {
    const id = employeeId(st.data);
    if (!id) { st.hrErr = "반영 대상 직원 번호를 찾지 못했습니다."; paint(); return; }
    st.hrLoading = true;
    try { st.hr = await api("/api/hr/" + encodeURIComponent(id)); st.hr = { id, data: st.hr }; }
    catch (e) { st.hrErr = "반영 결과를 불러오지 못했습니다. " + e.message; }
    st.hrLoading = false; paint();
  }
  async function doAction(path, body) {
    st.actionErr = "";
    try { await postJson("/api/runs/" + encodeURIComponent(runId) + path, body); }
    catch (e) { st.actionErr = e.message; paint(); return; }
    st.rejecting = false; st.last = ""; if (!st.awaitEdit) st.notice = "";
    stopPoll(); tick();
  }
  async function openDoc(name) {
    st.doc = name; st.docErr = "";
    if (st.docCache[name] === undefined) {
      try { st.docCache[name] = await api("/api/runs/" + encodeURIComponent(runId) + "/files/" + encodeURIComponent(name)); }
      catch (e) { st.docErr = "문서를 불러오지 못했습니다. " + e.message; }
    }
    paint();
  }

  function kvTable(obj) {
    const rows = Object.keys(obj || {}).map((k) => {
      const v = obj[k];
      return `<tr><th>${esc(k)}</th><td>${typeof v === "object" && v !== null ? `<pre>${esc(pretty(v))}</pre>` : esc(v)}</td></tr>`;
    });
    return `<div class="table-wrap"><table><tbody>${rows.join("")}</tbody></table></div>`;
  }
  // changes 모양은 약속 문서에 없어 가정: {항목: 값} 또는 {항목: {before|현재, after|반영 후}}
  function changesTable(changes) {
    const keys = Object.keys(changes || {});
    if (!keys.length) return '<p class="hint">반영될 변경 값이 없습니다.</p>';
    const rows = keys.map((k) => {
      const v = changes[k];
      let cur = "-", aft = v;
      if (v && typeof v === "object" && !Array.isArray(v)) {
        const c = ["before", "current", "from", "현재"].find((x) => x in v);
        const a = ["after", "new", "to", "반영 후", "반영후"].find((x) => x in v);
        if (c !== undefined || a !== undefined) { cur = c !== undefined ? v[c] : "-"; aft = a !== undefined ? v[a] : ""; }
      }
      const f = (x) => (typeof x === "object" && x !== null ? `<pre>${esc(pretty(x))}</pre>` : esc(x));
      return `<tr><td>${esc(k)}</td><td>${f(cur)}</td><td>${f(aft)}</td></tr>`;
    });
    return `<div class="table-wrap"><table><thead><tr><th>항목</th><th>현재</th><th>반영 후</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  }

  function paint() {
    const d = st.data; if (!d) return;
    const run = d.run, steps = d.steps || [], docs = d.documents || [], pending = d.pending;
    let h = `<section class="card"><h2>실행 상세 ${badge(run.status)}</h2>
      <p>${esc(run.request_text)}</p>
      <p class="hint">기준일 ${esc(run.ref_date)} · 시작 ${esc(fmtTime(run.created_at))} · 실행 번호 ${esc(run.run_id)}</p>
      <div class="summary">
        <div><small>총 시간</small><b>${esc(fmtMs(run.duration_ms))}</b></div>
        <div><small>토큰(입력/출력)</small><b>${esc(run.tokens_in)} / ${esc(run.tokens_out)}</b></div>
        <div><small>추정 비용</small><b>${esc(fmtCost(run.cost_usd))}</b></div>
        <div><small>LLM 호출 수</small><b>${esc(run.llm_calls)}</b></div>
      </div>`;
    if (run.error) h += '<ul class="warnings"><li>' + esc(typeof run.error === "string" ? run.error : pretty(run.error)) + "</li></ul>";
    if (st.notice) h += `<p class="notice">${esc(st.notice)}</p>`;
    if (run.status === "running") h += '<p class="hint">실행 중입니다. 2초마다 상태를 새로 불러옵니다.</p>';
    if ((d.warnings || []).length) h += '<ul class="warnings">' + d.warnings.map((w) => `<li>${esc(w)}</li>`).join("") + "</ul>";
    if (st.actionErr) h += errBox(st.actionErr);
    h += "</section>";

    if (run.status === "paused") {
      h += `<section class="card panel"><h2>일시 중단</h2><p>LLM 일시 오류로 멈췄습니다. 이어하면 같은 지점부터 계속합니다.</p><button id="btn-resume" class="primary" type="button">이어하기</button></section>`;
    }
    if (pending && pending.type === "question") {
      h += `<section class="card panel"><h2>확인이 필요합니다</h2><p>${esc(pending.message)}</p>`;
      if ((pending.options || []).length) h += '<div class="options">' + pending.options.map((o, k) => `<button type="button" class="opt" data-k="${k}">${esc(o)}</button>`).join("") + "</div>";
      h += `<label>직접 입력<input id="ans-text" type="text"></label><button id="btn-answer" class="primary" type="button">답변 보내기</button></section>`;
    }
    if (pending && pending.type === "approval") {
      const pv = pending.preview || {};
      h += `<section class="card panel"><h2>승인 요청</h2><p>${esc(pending.message)}</p>
        ${pv.employee_id ? `<p class="hint">대상 직원: ${esc(pv.employee_id)}</p>` : ""}
        <h3>반영될 변경 값</h3>${changesTable(pv.changes)}`;
      if ((pv.warnings || []).length) h += '<ul class="warnings">' + pv.warnings.map((w) => `<li>${esc(w)}</li>`).join("") + "</ul>";
      if (docs.length) h += "<h3>결과 문서</h3><p class=\"hint\">아래 「결과 문서」에서 내용을 확인한 뒤 결정하십시오.</p>" +
        '<p>' + docs.map((x) => `<a href="#" class="doc-link" data-name="${esc(x.name)}">${esc(x.title || x.name)}</a>`).join(" · ") + "</p>";
      const ch = pv.changes || {};
      const aft = (k) => (ch[k] && typeof ch[k] === "object" ? ch[k].after : undefined);
      const defCode = String(aft("상실사유 코드") ?? "");
      const defDate = String(aft("퇴사일") ?? "");
      const codes = LOSS_CODES.includes(defCode) || !defCode ? LOSS_CODES : [defCode].concat(LOSS_CODES);
      h += `<details class="edit-box"><summary>값 고쳐서 승인</summary>
        <div class="row"><label>상실사유 코드<select id="edit-code" data-def="${esc(defCode)}">${codes.map((c) => `<option value="${esc(c)}"${c === defCode ? " selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
        <label>퇴사일<input id="edit-date" type="date" value="${/^\d{4}-\d{2}-\d{2}$/.test(defDate) ? esc(defDate) : ""}" data-def="${esc(defDate)}"></label></div>
        <p class="hint">값을 바꾸고 [승인]을 누르면 바뀐 값으로 다시 계산하고, 새 미리보기를 확인한 뒤 다시 승인해야 반영됩니다.</p></details>`;
      if (st.rejecting) {
        h += `<label>반려 사유<input id="rej-text" type="text" placeholder="사유를 입력해 주십시오"></label>
          <div class="actions"><button id="btn-reject-ok" class="danger" type="button">반려 확정</button><button id="btn-reject-cancel" type="button">취소</button></div>`;
      } else {
        h += '<div class="actions"><button id="btn-approve" class="primary" type="button">승인</button><button id="btn-reject" class="danger" type="button">반려</button></div>';
      }
      h += "</section>";
    }

    // 단계 시간 막대
    if (steps.length) {
      const max = Math.max.apply(null, steps.map((s) => s.duration_ms || 0));
      h += '<section class="card"><h2>단계별 소요 시간</h2><div class="bars">' + steps.map((s) => {
        const w = max > 0 ? Math.max(1, Math.round(((s.duration_ms || 0) / max) * 100)) : 1;
        const isMax = max > 0 && (s.duration_ms || 0) === max;
        return `<div class="bar-row"><span class="bar-label" title="${esc(s.name)}">${esc(s.idx)}. ${esc(s.name)}</span><div class="bar-track"><div class="bar${isMax ? " max" : ""}" style="width:${w}%"></div></div><span>${esc(fmtMs(s.duration_ms))}${isMax ? ' <span class="tag-max">병목</span>' : ""}</span></div>`;
      }).join("") + "</div></section>";

      h += '<section class="card"><h2>실행 로그</h2><p class="hint">행을 누르면 입력과 출력이 펼쳐집니다.</p><div class="table-wrap"><table><thead><tr><th>순번</th><th>종류</th><th>이름</th><th>이유</th><th>결과 요약</th><th class="num">소요(ms)</th><th class="num">토큰</th></tr></thead><tbody>';
      steps.forEach((s) => {
        const sum = summarize(s);
        h += `<tr class="clickable step-row${ATTN_STEPS.includes(s.name) ? " attn" : ""}" data-idx="${esc(s.idx)}"><td>${esc(s.idx)}</td><td>${esc(KIND_LABEL[s.kind] || s.kind)}</td><td>${esc(s.name)}</td><td>${esc(s.reason)}</td><td>${s.ok === false ? "<strong>실패</strong> " : ""}${esc(sum)}</td><td class="num">${esc(s.duration_ms)}</td><td class="num">${esc((s.tokens_in || 0) + (s.tokens_out || 0))}</td></tr>`;
        if (st.openSteps.has(s.idx)) {
          h += `<tr class="detail"><td colspan="7"><div class="detail-grid"><div><strong>입력</strong><pre>${esc(pretty(s.input))}</pre></div><div><strong>출력</strong><pre>${esc(pretty(s.output))}</pre></div></div></td></tr>`;
        }
      });
      h += "</tbody></table></div></section>";
    }

    if (docs.length) {
      h += '<section class="card"><h2>결과 문서</h2><div class="doclist">' +
        docs.map((x) => `<button type="button" class="doc-link${st.doc === x.name ? " sel" : ""}" data-name="${esc(x.name)}">${esc(x.title || x.name)}</button>`).join("") + "</div>";
      if (st.docErr) h += errBox(st.docErr);
      if (st.doc && st.docCache[st.doc] !== undefined) h += `<div class="md">${renderMarkdown(st.docCache[st.doc])}</div>`;
      else if (!st.doc) h += '<p class="hint">문서를 선택하면 내용이 표시됩니다.</p>';
      h += "</section>";
    }

    if (run.status === "done") {
      h += '<section class="card"><h2>인사·급여 시스템 반영 결과</h2>';
      if (st.hrErr) h += errBox(st.hrErr);
      else if (st.hr) h += `<p class="hint">직원 ${esc(st.hr.id)}의 현재 값입니다.</p>` + kvTable(st.hr.data);
      else h += '<p class="hint">불러오는 중입니다</p>';
      h += "</section>";
    }

    $view.innerHTML = h;
    bind();
  }

  function summarize(s) {
    const o = s.output;
    if (o === null || o === undefined) return "";
    let t;
    if (typeof o === "object") {
      if (o.error && o.error.message) t = o.error.message;
      else if (o.message) t = o.message;
      else t = JSON.stringify(o);
    } else t = String(o);
    return t.length > 90 ? t.slice(0, 90) + "…" : t;
  }

  function bind() {
    const q = (sel) => $view.querySelector(sel);
    $view.querySelectorAll(".step-row").forEach((tr) => tr.addEventListener("click", () => {
      const idx = Number(tr.dataset.idx);
      if (st.openSteps.has(idx)) st.openSteps.delete(idx); else st.openSteps.add(idx);
      paint();
    }));
    $view.querySelectorAll(".doc-link").forEach((a) => a.addEventListener("click", (ev) => { ev.preventDefault(); openDoc(a.dataset.name); }));
    const resume = q("#btn-resume");
    if (resume) resume.addEventListener("click", () => { resume.disabled = true; doAction("/resume"); });
    $view.querySelectorAll(".opt").forEach((b) => b.addEventListener("click", () => doAction("/answer", { answer: d0().pending.options[Number(b.dataset.k)] })));
    const ans = q("#btn-answer");
    if (ans) ans.addEventListener("click", () => {
      const v = q("#ans-text").value.trim();
      if (!v) { st.actionErr = "답변을 입력하거나 선택지를 눌러 주십시오."; paint(); return; }
      doAction("/answer", { answer: v });
    });
    const ap = q("#btn-approve");
    if (ap) ap.addEventListener("click", () => {
      const edits = {};
      const c = q("#edit-code"), dt = q("#edit-date");
      if (c && c.value !== c.dataset.def) edits.loss_code = c.value;
      if (dt && dt.value && dt.value !== dt.dataset.def) edits.resign_date = dt.value;
      const body = { decision: "approve" };
      if (Object.keys(edits).length) body.edits = edits;
      st.awaitEdit = !!body.edits;
      ap.disabled = true;
      doAction("/approve", body).then(() => { if (st.actionErr) st.awaitEdit = false; });
    });
    const rj = q("#btn-reject");
    if (rj) rj.addEventListener("click", () => { st.rejecting = true; paint(); const i = q("#rej-text"); if (i) i.focus(); });
    const rc = q("#btn-reject-cancel");
    if (rc) rc.addEventListener("click", () => { st.rejecting = false; paint(); });
    const rok = q("#btn-reject-ok");
    if (rok) rok.addEventListener("click", () => {
      const c = q("#rej-text").value.trim();
      if (!c) { st.actionErr = "반려 사유를 입력해 주십시오."; paint(); return; }
      doAction("/approve", { decision: "reject", comment: c });
    });
  }
  function d0() { return st.data; }

  tick();
}

// ---------- 시작 ----------
loadHealth();
route();
