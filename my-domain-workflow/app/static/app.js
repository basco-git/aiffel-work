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
  const dot = '<i class="dot"></i>';
  if (!health) { el.className = "chip conn-text"; el.textContent = "연결 확인 중입니다"; return; }
  if (health.error) { el.className = "chip conn-text bad"; el.innerHTML = dot + esc("서버 연결 실패: " + health.error); return; }
  el.className = "chip conn-text";
  const provider = s.provider || health.provider || "-";
  const model = s.model || health.model || "-";
  el.innerHTML = dot + esc(`${provider} · ${model}` + (apiKey ? " · 직접 입력한 키" : "") + (s.review ? " · 검토 단계 켬" : ""));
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
  delete document.body.dataset.route;
  const h = location.hash || "#/new";
  document.querySelectorAll("nav a").forEach((a) => {
    a.classList.toggle("active", (h.startsWith("#/runs") && a.dataset.nav === "runs") || (h.startsWith("#/new") && a.dataset.nav === "new") || (h.startsWith("#/data") && a.dataset.nav === "data"));
  });
  let m;
  if ((m = h.match(/^#\/runs\/([^/]+)$/))) return viewDetail(decodeURIComponent(m[1]));
  if (h === "#/runs") return viewList();
  if (h === "#/data") return viewData();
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
  </section>
  <section class="card">
    <h2>자동 시작(인사 시스템 웹훅)</h2>
    <p class="hint">인사 시스템에 퇴사가 등록되면 <code>POST /api/webhook/offboarding</code>으로 이벤트가 들어와, 요청문을 쓰지 않아도 실행이 시작됩니다. 시작만 자동이고 인사 DB 반영은 담당자 승인 뒤에만 합니다. 아래 버튼은 가상 인사 시스템이 퇴사 등록 이벤트(강서연 E006, 2026-12-31, 개인 사정, 코드 11, DC형)를 보낸 것처럼 시연합니다.</p>
    <div class="row"><button id="btn-hook" type="button">퇴사 등록 이벤트 보내기(시연)</button></div>
    <div id="hook-msg"></div>
  </section>`;
  document.getElementById("btn-hook").addEventListener("click", async (ev) => {
    const hm = document.getElementById("hook-msg");
    ev.target.disabled = true;
    hm.innerHTML = '<p class="hint">이벤트를 보내는 중입니다</p>';
    try {
      const r = await postJson("/api/webhook/demo", {});
      location.hash = "#/runs/" + encodeURIComponent(r.run_id);
    } catch (e) {
      hm.innerHTML = errBox(e.message);
      ev.target.disabled = false;
    }
  });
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

function triggerTag(t) {
  if (!t || t === "manual") return "";
  return `<span class="badge trigger" title="인사 시스템 웹훅으로 자동 시작">${t === "webhook-demo" ? "웹훅(시연)" : "웹훅"}</span> `;
}

// ---------- 실행 목록 ----------
async function viewList() {
  $view.innerHTML = '<section class="card"><h2>실행 목록</h2><div id="list-body"><span class="hint">불러오는 중입니다</span></div></section>';
  const body = document.getElementById("list-body");
  attachReset();
  try {
    const rows = await api("/api/runs");
    if (!rows.length) { body.innerHTML = '<p class="hint">아직 실행 기록이 없습니다.</p>'; return; }
    body.innerHTML = '<div class="table-wrap"><table><thead><tr><th>시작 시각</th><th>제목</th><th>상태</th><th class="num">시간</th><th class="num">토큰</th><th class="num">비용</th><th class="num">LLM 호출</th></tr></thead><tbody>' +
      rows.map((r) => `<tr class="clickable" data-id="${esc(r.run_id)}"><td>${esc(fmtTime(r.created_at))}</td><td>${triggerTag(r.trigger)}${esc(r.title)}</td><td>${badge(r.status)}</td><td class="num">${esc(fmtMs(r.duration_ms))}</td><td class="num">${esc(r.tokens)}</td><td class="num">${esc(fmtCost(r.cost_usd))}</td><td class="num">${esc(r.llm_calls)}</td></tr>`).join("") +
      "</tbody></table></div>";
    body.querySelectorAll("tr.clickable").forEach((tr) => tr.addEventListener("click", () => { location.hash = "#/runs/" + encodeURIComponent(tr.dataset.id); }));
  } catch (e) {
    body.innerHTML = errBox("실행 목록을 불러오지 못했습니다. " + e.message);
  }
}

// ---------- 데모 초기화(실행 목록·원본 데이터 공용) ----------
function attachReset(after) {
  $view.insertAdjacentHTML("beforeend", `<section class="card small"><p class="hint">같은 직원을 다시 시험하려면 초기화하세요(실행 기록은 남습니다).</p>
    <button id="btn-reset" type="button">데모 데이터 초기화</button> <span id="reset-msg" class="hint"></span></section>`);
  let armed = false;
  document.getElementById("btn-reset").addEventListener("click", async (ev) => {
    const out = document.getElementById("reset-msg");
    if (!armed) { armed = true; out.textContent = "한 번 더 누르면 반영 기록을 지웁니다"; setTimeout(() => { if (armed) { armed = false; out.textContent = ""; } }, 6000); return; }
    armed = false; ev.target.disabled = true;
    try {
      const r = await postJson("/api/demo/reset", {});
      out.textContent = `반영 기록 ${r.cleared}건을 지웠습니다` + (r.cleared_overrides !== undefined ? ` · 고친 값 ${r.cleared_overrides}건도 원래대로 되돌렸습니다` : "");
      if (after) after();
    } catch (e) { out.textContent = e.message; }
    ev.target.disabled = false;
  });
}

// ---------- 원본 데이터 (api-contract.md 「원본 데이터 API」 기준) ----------
function pick(o, names) { for (const n of names) if (o && o[n] !== undefined) return o[n]; return undefined; }
function won(n) { return Number(n).toLocaleString("ko-KR"); }
function showField(f, v) {
  if (v === null || v === undefined || v === "") return "-";
  if (f.type === "bool") return v ? "예" : "아니요";
  if (f.type === "int") return won(v) + (/wage|bonus|pay|dc_/.test(f.key) ? "원" : "");
  if (f.type === "wages") return Array.isArray(v) ? v.map((w) => `${w.month} ${won(w.amount)}원(${w.days}일)`).join(" / ") : String(v);
  if (f.type === "items") return Array.isArray(v) ? v.map((x) => `${x.name}:${x.status}`).join(", ") : String(v);
  return String(v);
}
function hrText(hr) {
  if (!hr || typeof hr !== "object") return "-";
  const g = (k) => (hr[k] === null || hr[k] === undefined || hr[k] === "" ? "-" : hr[k]);
  return `${g("재직상태")} · 퇴사일 ${g("퇴사일")} · 코드 ${g("상실사유 코드")} · 정산액 ${hr["정산액"] === null || hr["정산액"] === undefined ? "-" : won(hr["정산액"]) + "원"}`;
}

async function viewData() {
  document.body.dataset.route = "data";
  $view.innerHTML = `<section class="card"><h2>원본 데이터</h2>
    <p class="hint">모두 가상 데이터입니다. 고친 값은 원본 파일이 아니라 데모 DB에 저장되고 [데모 데이터 초기화]로 원래대로 돌아갑니다.</p>
    <div class="tabs"><button type="button" class="tab sel" data-tab="emp">직원 데이터</button><button type="button" class="tab" data-tab="rules">계산·법령 기준(읽기 전용)</button><span id="tab-tools" class="tab-tools"></span></div>
    <div id="tab-body"></div></section>`;
  const body = document.getElementById("tab-body");
  const tabs = $view.querySelectorAll(".tab");
  tabs.forEach((t) => t.addEventListener("click", () => {
    tabs.forEach((o) => o.classList.toggle("sel", o === t));
    if (t.dataset.tab === "emp") tabEmployees(body); else tabRules(body);
  }));
  attachReset(() => { tabs.forEach((o) => o.classList.toggle("sel", o.dataset.tab === "emp")); tabEmployees(body); });
  tabEmployees(body);
}

async function tabEmployees(body) {
  body.innerHTML = '<p class="hint">불러오는 중입니다</p>';
  let schema, rows;
  try {
    [schema, rows] = await Promise.all([api("/api/data/schema"), api("/api/data/employees")]);
  } catch (e) { body.innerHTML = errBox("원본 데이터를 불러오지 못했습니다. " + e.message); return; }
  const fields = schema.fields || [];
  const idLabel = (schema.id_field && schema.id_field.label) || "사번";
  const nameF = fields.find((f) => f.key === "name") || { key: "name", label: "이름", type: "text" };
  const rest = fields.filter((f) => f.key !== "name");

  // [직원 추가]는 탭 줄 오른쪽 끝에 둔다(사용자 요청 2026-12-14)
  const tools = document.getElementById("tab-tools");
  if (tools) tools.innerHTML = '<button type="button" id="btn-add" class="primary">직원 추가</button>';
  let h = '<div id="form-slot-new"></div>';
  h += `<div class="table-wrap data-wrap"><table class="data"><thead><tr><th class="stick1">${esc(idLabel)}</th><th class="stick2">${esc(nameF.label)}</th>` +
    rest.map((f) => `<th>${esc(f.label)}</th>`).join("") + "<th>반영 상태</th><th>수정</th></tr></thead><tbody>";
  rows.forEach((r, i) => {
    const mf = r.modified_fields || [];
    const cell = (f) => {
      const mod = mf.includes(f.key);
      const orig = mod && r.original ? ` title="원본: ${esc(showField(f, r.original[f.key]))}"` : "";
      return `<td class="${mod ? "mod" : ""}"${orig}>${esc(showField(f, r.values[f.key]))}${mod ? ' <span class="chip">수정됨</span>' : ""}</td>`;
    };
    h += `<tr><td class="stick1">${esc(r.employee_id)}${r.added ? ' <span class="chip add">추가</span>' : ""}</td>` +
      `<td class="stick2${mf.includes("name") ? " mod" : ""}">${esc(r.values.name)}${mf.includes("name") ? ' <span class="chip">수정됨</span>' : ""}</td>` +
      rest.map(cell).join("") + `<td>${esc(hrText(r.hr_state))}</td><td><button type="button" class="edit" data-i="${i}">수정</button></td></tr>` +
      `<tr class="detail" hidden id="edit-row-${i}"><td colspan="${rest.length + 4}"><div class="slot"></div></td></tr>`;
  });
  h += "</tbody></table></div>";
  body.innerHTML = h;

  // 목록형(wages, items) 편집기
  function listEditor(f, cur) {
    const list = Array.isArray(cur) ? cur : [];
    const isW = f.type === "wages";
    const opts = f.item_options || ["회수완료", "미회수"];
    const rowHtml = (x) => isW
      ? `<div class="le-row"><input type="text" data-c="month" placeholder="YYYY-MM" value="${esc(x.month ?? "")}"><input type="number" data-c="amount" placeholder="금액" value="${esc(x.amount ?? "")}"><input type="number" data-c="days" placeholder="일수" value="${esc(x.days ?? "")}"><button type="button" class="le-del">삭제</button></div>`
      : `<div class="le-row"><input type="text" data-c="name" placeholder="이름" value="${esc(x.name ?? "")}"><select data-c="status">${opts.map((o) => `<option${o === x.status ? " selected" : ""}>${esc(o)}</option>`).join("")}</select><button type="button" class="le-del">삭제</button></div>`;
    return `<div class="list-edit" data-k="${esc(f.key)}" data-t="${f.type}" data-opts="${esc(JSON.stringify(opts))}">${list.map(rowHtml).join("")}<button type="button" class="le-add">행 추가</button></div>`;
  }
  function readList(el) {
    const isW = el.dataset.t === "wages";
    return Array.from(el.querySelectorAll(".le-row")).map((r) => {
      const g = (c) => r.querySelector(`[data-c="${c}"]`).value;
      return isW ? { month: g("month").trim(), amount: g("amount") === "" ? null : Number(g("amount")), days: g("days") === "" ? null : Number(g("days")) }
        : { name: g("name").trim(), status: g("status") };
    });
  }

  function openForm(slot, row, isNew, closeFn) {
    const cur = (k) => (row ? row.values[k] : undefined);
    let f = '<form class="edit-form"><div class="grid-form">';
    if (isNew) f += `<label>${esc(idLabel)} *<input type="text" data-id="1" placeholder="예) E900"></label>`;
    else f += `<label>${esc(idLabel)}<input type="text" value="${esc(row.employee_id)}" readonly></label>`;
    fields.forEach((fd) => {
      const v = cur(fd.key);
      const req = isNew && (schema.fields.find((x) => x.key === fd.key) || {}).required_on_create ? " *" : "";
      let input;
      if (fd.type === "select") {
        input = `<select data-k="${esc(fd.key)}" data-t="text">${(fd.options || []).map((o) => `<option value="${esc(o)}"${String(o) === String(v) ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
      } else if (fd.type === "bool") {
        input = `<input type="checkbox" data-k="${esc(fd.key)}" data-t="bool"${v ? " checked" : ""}>`;
      } else if (fd.type === "int") {
        input = `<input type="number" data-k="${esc(fd.key)}" data-t="int" value="${esc(v ?? "")}">`;
      } else if (fd.type === "date") {
        input = `<input type="date" data-k="${esc(fd.key)}" data-t="date" value="${esc(v ?? "")}">`;
      } else if (fd.type === "wages" || fd.type === "items") {
        input = listEditor(fd, v);
      } else {
        input = `<input type="text" data-k="${esc(fd.key)}" data-t="text" value="${esc(v ?? "")}">`;
      }
      f += `<label class="${fd.type === "wages" || fd.type === "items" ? "wide" : ""}">${esc(fd.label)}${req}${input}</label>`;
    });
    f += '</div><div class="actions"><button type="submit" class="primary">저장</button><button type="button" class="cancel">취소</button><span class="error form-err" hidden></span></div></form>';
    slot.innerHTML = f;
    const form = slot.querySelector("form"), err = slot.querySelector(".form-err");
    slot.querySelector(".cancel").addEventListener("click", closeFn);
    form.addEventListener("click", (ev) => {
      const t = ev.target;
      if (t.classList.contains("le-del")) t.closest(".le-row").remove();
      if (t.classList.contains("le-add")) {
        const box = t.closest(".list-edit"), isW = box.dataset.t === "wages";
        const opts = JSON.parse(box.dataset.opts || "[]");
        t.insertAdjacentHTML("beforebegin", isW
          ? '<div class="le-row"><input type="text" data-c="month" placeholder="YYYY-MM"><input type="number" data-c="amount" placeholder="금액"><input type="number" data-c="days" placeholder="일수"><button type="button" class="le-del">삭제</button></div>'
          : `<div class="le-row"><input type="text" data-c="name" placeholder="이름"><select data-c="status">${opts.map((o) => `<option>${esc(o)}</option>`).join("")}</select><button type="button" class="le-del">삭제</button></div>`);
      }
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault(); err.hidden = true;
      const out = {};
      form.querySelectorAll("[data-k]").forEach((el) => {
        const k = el.dataset.k, t = el.dataset.t;
        if (t === "bool") out[k] = el.checked;
        else if (t === "int") out[k] = el.value === "" ? null : Number(el.value);
        else if (t === "date") out[k] = el.value === "" ? null : el.value;
        else if (t === "wages" || t === "items") out[k] = readList(el);
        else out[k] = el.value;
      });
      let values = out, url, method, payload;
      if (isNew) {
        const id = form.querySelector("[data-id]").value.trim();
        if (!id) { err.textContent = "사번을 입력해 주십시오."; err.hidden = false; return; }
        url = "/api/data/employees"; method = "POST"; payload = { employee_id: id, values };
      } else {
        values = {};
        Object.keys(out).forEach((k) => { if (JSON.stringify(out[k]) !== JSON.stringify(row.values[k])) values[k] = out[k]; });
        if (!Object.keys(values).length) { err.textContent = "바뀐 값이 없습니다."; err.hidden = false; return; }
        url = "/api/data/employees/" + encodeURIComponent(row.employee_id); method = "PUT"; payload = { values };
      }
      try {
        await api(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        tabEmployees(body);
      } catch (e) { err.textContent = e.message; err.hidden = false; }
    });
  }
  document.getElementById("btn-add").addEventListener("click", () => {
    const slot = document.getElementById("form-slot-new");
    openForm(slot, null, true, () => { slot.innerHTML = ""; });
  });
  body.querySelectorAll(".edit").forEach((b) => b.addEventListener("click", () => {
    const i = Number(b.dataset.i), tr = document.getElementById("edit-row-" + i);
    if (!tr.hidden) { tr.hidden = true; return; }
    tr.hidden = false;
    openForm(tr.querySelector(".slot"), rows[i], false, () => { tr.hidden = true; });
  }));
}

async function tabRules(body) {
  const tools = document.getElementById("tab-tools");
  if (tools) tools.innerHTML = "";
  body.innerHTML = '<p class="hint">불러오는 중입니다</p>';
  let data;
  try { data = await api("/api/data/rules"); }
  catch (e) { body.innerHTML = errBox("기준을 불러오지 못했습니다. " + e.message); return; }
  let h = data.basis_note ? `<p class="hint">${esc(data.basis_note)}</p>` : "";
  (data.tables || []).forEach((t) => {
    const cols = t.columns || [];
    h += `<h3>${esc(t.title)}</h3><div class="table-wrap"><table><thead><tr>${cols.map((c) => `<th>${esc(c.label)}</th>`).join("")}</tr></thead><tbody>` +
      (t.rows || []).map((r) => "<tr>" + cols.map((c) => {
        const v = r[c.key];
        const unv = (c.key === "status" || c.label === "확인 상태") && String(v ?? "").includes("미확인");
        return `<td class="${unv ? "unv" : ""}">${esc(v === null || v === undefined ? "" : v)}</td>`;
      }).join("") + "</tr>").join("") + "</tbody></table></div>";
  });
  body.innerHTML = h || '<p class="hint">표시할 기준이 없습니다.</p>';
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
  function changesTable(changes, labels) {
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
      const isCode = k === "상실사유 코드";
      const isMoney = /정산액|금액|수당|퇴직금|임금|부담금/.test(k);
      const f = (x) => {
        if (typeof x === "object" && x !== null) return `<pre>${esc(pretty(x))}</pre>`;
        if (isMoney && x !== "" && x !== null && x !== undefined && !isNaN(Number(x))) return esc(Number(x).toLocaleString("ko-KR") + "원");
        return esc(isCode ? codeLabel(labels, x) : x);
      };
      return `<tr><td>${esc(k)}</td><td>${f(cur)}</td><td>${f(aft)}</td></tr>`;
    });
    return `<div class="table-wrap"><table><thead><tr><th>항목</th><th>현재</th><th>반영 후</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  }

  const FALLBACK_LABELS = { "11": "개인 사정 자진퇴사", "12": "근로조건 변동 등 자진퇴사", "22": "폐업·도산", "23": "경영상 필요(권고사직·명예퇴직 포함)", "26-1": "근로자 귀책", "26-2": "근로자 귀책", "26-3": "근로자 귀책", "31": "정년", "32": "계약만료", "41": "고용보험 비적용", "42": "이중고용" };
  function codeLabel(labels, code) {
    const c = String(code === null || code === undefined ? "" : code);
    if (!c) return "";
    const l = (labels && labels[c]) || FALLBACK_LABELS[c];
    return l ? `${c} (${l})` : c;
  }
  function optionText(o, pv) {
    const c = String(o);
    const l = (pv && pv.code_labels && pv.code_labels[c]) || FALLBACK_LABELS[c];
    return l && /^\d{2}(-\d)?$/.test(c) ? `${c} ${l}` : c;
  }
  function paint() {
    const d = st.data; if (!d) return;
    const run = d.run, steps = d.steps || [], docs = d.documents || [], pending = d.pending;
    document.body.dataset.route = "detail";
    // ----- 메인 열 -----
    let h = `<section class="card"><h2>실행 상세 ${badge(run.status)} ${triggerTag(run.trigger)}</h2>
      <p class="req">${esc(run.request_text)}</p>
      <p class="hint">기준일 ${esc(run.ref_date)} · 시작 ${esc(fmtTime(run.created_at))}</p>`;
    if (run.error) h += '<ul class="warnings"><li>' + esc(typeof run.error === "string" ? run.error : pretty(run.error)) + "</li></ul>";
    if (st.notice) h += `<p class="notice">${esc(st.notice)}</p>`;
    if (run.status === "running" || run.status === "applying") h += '<p class="hint">진행 중입니다. 2초마다 상태를 새로 불러옵니다.</p>';
    if ((d.warnings || []).length) h += '<ul class="warnings">' + d.warnings.map((w) => `<li>${esc(w)}</li>`).join("") + "</ul>";
    if (st.actionErr) h += errBox(st.actionErr);
    h += "</section>";

    if (run.status === "paused") {
      h += `<section class="card panel"><h2>일시 중단</h2><p>LLM 일시 오류로 멈췄습니다. 이어하면 같은 지점부터 계속합니다.</p><button id="btn-resume" class="primary" type="button">이어하기</button></section>`;
    }
    if (pending && pending.type === "question") {
      h += `<section class="card panel"><h2>확인이 필요합니다</h2><p>${esc(pending.message)}</p>`;
      if ((pending.options || []).length) h += '<div class="options">' + pending.options.map((o, k) => `<button type="button" class="opt" data-k="${k}">${esc(optionText(o, pending.preview))}</button>`).join("") + "</div>";
      h += `<label>직접 입력<input id="ans-text" type="text"></label><button id="btn-answer" class="primary" type="button">답변 보내기</button></section>`;
    }
    if (pending && pending.type === "approval") {
      const pv = pending.preview || {};
      const labels = pv.code_labels || {};
      const cr = pv.code_review && typeof pv.code_review === "object" ? pv.code_review : null;
      const ch = pv.changes || {};
      const aft = (k) => (ch[k] && typeof ch[k] === "object" ? ch[k].after : undefined);
      const defCode = String(aft("상실사유 코드") ?? (cr && cr.final_code) ?? "");
      const defDate = String(aft("퇴사일") ?? "");
      const needFix = !!(cr && (cr.match === false || cr.needs_human));

      if (cr) {
        const exp = cr.expected_code ? (cr.expected_label ? `${cr.expected_code} (${cr.expected_label})` : codeLabel(labels, cr.expected_code)) : "-";
        const fin = cr.final_code ? (cr.final_label ? `${cr.final_code} (${cr.final_label})` : codeLabel(labels, cr.final_code)) : "-";
        h += `<section class="card"><h2>상실사유 코드 검토</h2><div class="table-wrap"><table><tbody>
          <tr><th>퇴사 경위</th><td>${esc(cr.category_label || "-")}</td></tr>
          <tr><th>기대 코드</th><td>${esc(exp)}</td></tr>
          <tr><th>확정 코드</th><td>${esc(fin)}</td></tr>
          <tr><th>일치 여부</th><td>${cr.match === false ? '<strong class="tag-max">불일치</strong>' : cr.match === true ? "일치" : "-"}${cr.needs_human ? ' <strong class="tag-max">담당자 확인 필요</strong>' : ""}</td></tr>
          ${cr.corrected ? `<tr class="attn"><th>코드 바로잡음</th><td><strong>인사 프로그램 입력값: ${esc(cr.program_label ? cr.program_code + " (" + cr.program_label + ")" : codeLabel(labels, cr.program_code) || "-")} → 바로잡은 코드: ${esc(fin)}</strong></td></tr>` : ""}
          <tr><th>판단 이유</th><td>${esc(cr.reason || "-")}</td></tr></tbody></table></div>
          ${needFix && cr.edit_hint ? `<p class="notice strong">${esc(cr.edit_hint)}</p>` : ""}</section>`;
      }

      h += `<section class="card panel"><h2>승인 요청</h2><p>${esc(pending.message)}</p>
        ${pv.employee_id ? `<p class="hint">대상 직원: ${esc(pv.employee_id)}</p>` : ""}
        <h3>반영될 변경 값</h3>${changesTable(pv.changes, labels)}`;
      if ((pv.warnings || []).length) h += '<ul class="warnings">' + pv.warnings.map((w) => `<li>${esc(w)}</li>`).join("") + "</ul>";
      const codes = !defCode || LOSS_CODES.includes(defCode) ? LOSS_CODES : [defCode].concat(LOSS_CODES);
      h += `<details class="edit-box"${needFix ? " open" : ""}><summary>값 고쳐서 승인 <span class="hint">에이전트가 만든 값이 실제와 다를 때만 씁니다(예: 퇴사일 변경, 상실코드 불일치)</span></summary>
        ${needFix && cr.edit_hint ? `<p class="notice strong">${esc(cr.edit_hint)}</p>` : ""}
        <div class="row"><label>상실사유 코드<select id="edit-code" data-def="${esc(defCode)}">${codes.map((c) => {
          const l = labels[c] || FALLBACK_LABELS[c];
          return `<option value="${esc(c)}"${c === defCode ? " selected" : ""}>${esc(l ? c + " — " + l : c)}</option>`;
        }).join("")}</select></label>
        <label>퇴사일<input id="edit-date" type="date" value="${/^\d{4}-\d{2}-\d{2}$/.test(defDate) ? esc(defDate) : ""}" data-def="${esc(defDate)}"></label></div>
        <p class="hint">값을 바꾸고 [승인]을 누르면 다시 계산해 새 미리보기를 보여 드립니다. 확인 후 다시 승인하세요.</p></details>`;
      if (st.rejecting) {
        h += `<label>반려 사유<input id="rej-text" type="text" placeholder="사유를 입력해 주십시오"></label>
          <div class="actions"><button id="btn-reject-ok" class="danger" type="button">반려 확정</button><button id="btn-reject-cancel" type="button">취소</button></div>`;
      } else {
        h += '<div class="actions"><button id="btn-approve" class="primary" type="button">승인</button><button id="btn-reject" class="danger" type="button">반려</button></div>';
      }
      h += "</section>";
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

    // ----- 사이드 열 -----
    let s2 = `<section class="card"><h2>실행 수치</h2><div class="summary">
        <div><small>총 시간</small><b>${esc(fmtMs(run.duration_ms))}</b></div>
        <div><small>토큰(입력/출력)</small><b>${esc(run.tokens_in)} / ${esc(run.tokens_out)}</b></div>
        <div><small>추정 비용</small><b>${esc(fmtCost(run.cost_usd))}</b></div>
        <div><small>LLM 호출 수</small><b>${esc(run.llm_calls)}</b></div></div>
        ${run.cost_note ? `<p class="hint">${esc(run.cost_note)}</p>` : ""}
        <p class="hint">실행 번호 ${esc(run.run_id)}</p>
        <button id="btn-settings2" type="button">연결 설정</button></section>`;
    if (steps.length) {
      const max = Math.max.apply(null, steps.map((s) => s.duration_ms || 0));
      s2 += '<section class="card"><h2>단계별 소요 시간</h2><div class="bars">' + steps.map((s) => {
        const w = max > 0 ? Math.max(1, Math.round(((s.duration_ms || 0) / max) * 100)) : 1;
        const isMax = max > 0 && (s.duration_ms || 0) === max;
        return `<div class="bar-row"><span class="bar-label" title="${esc(s.name)}">${esc(s.idx)}. ${esc(s.name)}</span><div class="bar-track"><div class="bar${isMax ? " max" : ""}" style="width:${w}%"></div></div><span>${esc(fmtMs(s.duration_ms))}${isMax ? ' <span class="tag-max">병목</span>' : ""}</span></div>`;
      }).join("") + "</div></section>";

      s2 += '<section class="card"><h2>실행 로그</h2><p class="hint">단계를 누르면 입력과 출력이 펼쳐집니다.</p><div class="steps">';
      steps.forEach((s) => {
        const sum = summarize(s);
        const cls = (ATTN_STEPS.includes(s.name) ? " attn" : "") + (s.ok === false ? " fail" : "");
        const long = String(s.reason || "").length > 90;
        s2 += `<div class="step step-row${cls}" data-idx="${esc(s.idx)}"><div class="s-head"><span class="s-idx">${esc(s.idx)}</span><span class="tag kind-${esc(s.kind)}">${esc(KIND_LABEL[s.kind] || s.kind)}</span><span class="s-name" title="${esc(s.name)}">${esc(s.name)}</span><span class="s-ms">${esc(fmtMs(s.duration_ms))} · ${esc((s.tokens_in || 0) + (s.tokens_out || 0))}토큰</span></div>` +
          (s.reason ? `<p class="s-reason${long ? " clamp" : ""}">${esc(s.reason)}</p>${long ? '<button type="button" class="more">펼치기</button>' : ""}` : "") +
          (sum || s.ok === false ? `<p class="s-sum">${s.ok === false ? "<strong>실패</strong> " : ""}${esc(sum)}</p>` : "");
        if (st.openSteps.has(s.idx)) {
          s2 += `<div class="s-detail"><strong>입력</strong><pre>${esc(pretty(s.input))}</pre><strong>출력</strong><pre>${esc(pretty(s.output))}</pre></div>`;
        }
        s2 += "</div>";
      });
      s2 += "</div></section>";
    }

    $view.innerHTML = `<div class="layout"><div class="main-col">${h}</div><aside class="side-col">${s2}</aside></div>`;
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
    $view.querySelectorAll(".more").forEach((b) => b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const p = b.previousElementSibling; p.classList.toggle("clamp");
      b.textContent = p.classList.contains("clamp") ? "펼치기" : "접기";
    }));
    $view.querySelectorAll(".step-row").forEach((tr) => tr.addEventListener("click", (ev) => {
      if (ev.target.closest(".s-detail")) return;
      const idx = Number(tr.dataset.idx);
      if (st.openSteps.has(idx)) st.openSteps.delete(idx); else st.openSteps.add(idx);
      paint();
    }));
    $view.querySelectorAll(".doc-link").forEach((a) => a.addEventListener("click", (ev) => { ev.preventDefault(); openDoc(a.dataset.name); }));
    const set2 = q("#btn-settings2");
    if (set2) set2.addEventListener("click", openSettings);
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
