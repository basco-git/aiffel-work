"use strict";
// 화면 글은 모두 textContent로만 넣는다.
const $ = (id) => document.getElementById(id);
const app = {
  maxInput: 300, busy: false, conversation: null, lastConversation: null, openTurns: new Set(), openEvidence: new Set(),
  filter: "대기", inboxId: null, connection: null, rules: [], shown: "",
};

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function button(text, cls, onClick) {
  const node = el("button", text, cls);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

const modeName = { default: "기본 연결", openai: "내 OpenAI 키", local: "로컬 LLM" };

let errorTimer;
function showError(message) {
  clearTimeout(errorTimer);
  $("error").textContent = message || "";
  $("error").hidden = !message;
  if (message) errorTimer = setTimeout(() => { $("error").hidden = true; }, 8000);
}

async function api(path, body) {
  const options = body === undefined ? {} :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "요청을 처리하지 못했습니다.");
  return data;
}

async function guard(work) {
  showError("");
  try {
    await work();
  } catch (err) {
    showError(err.message);
  }
}

const categoryName = (c) => (c === "OTHER" ? "HR 외 문의" : c);
const clock = (time) => time.slice(11, 16);
const statusClass = { "담당자 확인 중": "waiting", "담당자 답변 도착": "replied", "추가 정보 필요": "need", "답변 완료": "done" };

function paragraphs(text) {
  const box = el("div", undefined, "text");
  let list = null;
  for (const line of text.split(/\n+/)) {
    const item = line.match(/^\s*[-•]\s+(.*)$/);
    if (item) {
      if (!list) box.append(list = el("ul"));
      list.append(el("li", item[1]));
    } else if (line.trim()) {
      list = null;
      box.append(el("p", line.trim()));
    }
  }
  return box;
}

// 답변(굵게)과 부연 설명(작게)을 이름표로 구분한다
function answerParts(turn) {
  const nodes = [];
  turn.parts.forEach((part, i) => {
    const name = turn.need_info ? "확인이 필요해요" : "답변" + (turn.parts.length > 1 ? " " + (i + 1) : "");
    const lead = el("div", undefined, "conclusion");
    lead.append(el("div", name, "label"), paragraphs(part.lead));
    nodes.push(lead);
    if (part.detail) {
      const detail = el("div", undefined, "detail");
      detail.append(el("div", "부연 설명", "label"), paragraphs(part.detail));
      nodes.push(detail);
    }
  });
  return nodes;
}

function clauseBox(clause, cls) {
  const box = el("details", undefined, "clause" + (cls ? " " + cls : ""));
  const head = el("summary", clause.title);
  head.append(el("small", clause.id));
  box.append(head, el("div", clause.body, "body"));
  if (clause.basis) box.append(el("div", "근거: " + clause.basis, "basis"));
  return box;
}

// ---------------------------------------------------------------- 공통 상태
async function loadState() {
  const state = await api("/api/state");
  app.maxInput = state.max_input;
  app.connection = state.connection;
  setRemaining(state.remaining);
  $("badge").textContent = state.waiting;
  $("badge").hidden = !state.waiting;
  $("badge").setAttribute("aria-label", "대기 " + state.waiting + "건");
  if (!$("topics").childElementCount) renderTopics(state.topics);
  count();
  return state;
}

function setRemaining(value) {
  app.remaining = value;
  count();
}

function count() {
  const length = $("question").value.trim().length;
  const own = app.connection && app.connection.mode !== "default";
  const left = own ? " · " + modeName[app.connection.mode] + " 사용 중"
    : app.remaining === undefined ? "" : " · 남은 문의 " + app.remaining + "회";
  $("counter").textContent = length + "/" + app.maxInput + "자" + left;
  $("counter").className = length > app.maxInput ? "over" : "";
}

function renderTopics(topics) {
  $("topics").replaceChildren(...topics.map((topic) => {
    const card = el("section", undefined, "topic");
    const head = el("header");
    head.append(icon(topic.icon), el("h3", topic.name));
    card.append(head, ...topic.questions.map((q) => button(q, "", () => send(q))));
    return card;
  }));
}

// ---------------------------------------------------------------- 문의와 대화
function placeComposer(inTalk) {
  $("home").hidden = inTalk;
  $("talk").hidden = !inTalk;
  const slot = $(inTalk ? "talk-composer" : "home-composer");
  if ($("composer").parentElement !== slot) slot.append($("composer"));
  $("question").placeholder = inTalk ? "이어서 궁금한 것을 적어 주세요" : "예: 연차는 언제까지 써야 하나요?";
}

function turnNode(turn, conversation) {
  const open = app.openTurns.has(turn.id);
  const box = el("div", undefined, "turn" + (open ? " open" : ""));
  box.dataset.turn = turn.id;
  const fold = button(undefined, "fold", () => {
    if (app.openTurns.has(turn.id)) app.openTurns.delete(turn.id);
    else app.openTurns.add(turn.id);
    renderTurns(conversation);
    document.querySelector(`[data-turn="${turn.id}"] .fold`).focus();
  });
  fold.setAttribute("aria-expanded", String(open));
  fold.append(el("span", turn.question, "q"));
  if (turn.status === "waiting") fold.append(el("span", "담당자 확인 중", "tag waiting"));
  if (turn.status === "replied") fold.append(el("span", "담당자 답변", "tag replied"));
  fold.append(el("span", clock(turn.time), "time"));
  box.append(fold);
  if (!open) return box;

  const answer = el("div", undefined, "answer");
  answer.append(el("div", "HR 안내 · " + clock(turn.time), "from"), ...answerParts(turn));
  const info = el("div", undefined, "info");
  info.append(el("span", categoryName(turn.category)), el("span", "확신도 " + Math.round(turn.confidence * 100) + "%"),
    el("span", "담당자 전달: " + (turn.handed ? "예" : "아니요")));
  const evidence = el("details", undefined, "evidence");
  evidence.open = app.openEvidence.has(turn.id);
  evidence.addEventListener("toggle", () => {
    if (evidence.open) app.openEvidence.add(turn.id);
    else app.openEvidence.delete(turn.id);
  });
  evidence.append(el("summary", "근거 보기"), el("h3", "이렇게 안내한 이유"), el("p", turn.reason || "-"),
    el("h3", "근거 규정"));
  if (turn.clauses.length) evidence.append(...turn.clauses.map((c) => clauseBox(c)));
  else evidence.append(el("p", "연결된 규정이 없습니다.", "muted"));
  answer.append(info, evidence);
  box.append(answer);

  if (turn.status === "waiting") {
    const notice = el("div", undefined, "notice");
    notice.append(el("span", "담당자 확인 중", "tag waiting"), el("span", "HR 담당자의 답변이 오면 이 자리에 보여 드립니다."));
    box.append(notice);
  }
  if (turn.status === "replied") {
    const staff = el("div", undefined, "staff");
    staff.append(el("div", "담당자 답변 · " + clock(turn.reply_time), "from"), el("div", turn.reply, "text"));
    box.append(staff);
  }
  if (turn.choices) {
    const choices = el("div", undefined, "choices");
    const act = (name, event) => guard(async () => {
      for (const b of choices.children) b.disabled = true;
      try {
        app.conversation = await api(`/api/conversations/${conversation.id}/turns/${turn.id}/${name}`, {});
        renderTurns(app.conversation);
        await loadState();
      } finally {
        for (const b of choices.children) b.disabled = false;
      }
    });
    choices.append(button("해결됐어요", "button primary", () => act("resolve")),
      button("담당자에게 문의", "button", () => act("forward")));
    box.append(choices);
  }
  if (turn.resolved) box.append(el("p", "해결된 문의로 표시했습니다.", "hint"));
  if (turn.need_info && turn === conversation.turns.at(-1)) {
    box.append(el("p", "아래 입력창에 이어서 적어 주시면 다시 찾아 드립니다.", "hint"));
  }
  return box;
}

function renderTurns(conversation) {
  app.shown = JSON.stringify(conversation);
  $("talk-title").textContent = conversation.title;
  $("turns").replaceChildren(...conversation.turns.map((t) => turnNode(t, conversation)));
}

function showConversation(conversation) {
  // 가장 최근 문답만 펼친다. 새 담당자 답변이 있으면 그 문답도 펼친다.
  app.conversation = conversation;
  app.lastConversation = conversation.id;
  app.openTurns = new Set([conversation.turns.at(-1).id]);
  app.openEvidence = new Set();
  if (conversation.replied_turn) app.openTurns.add(conversation.replied_turn);
  placeComposer(true);
  renderTurns(conversation);
  scrollToTurn(conversation.replied_turn || conversation.turns.at(-1).id);
}

function scrollToTurn(id) {
  const node = document.querySelector(`[data-turn="${id}"]`);
  if (node) $("talk-scroll").scrollTop += node.getBoundingClientRect().top - $("talk-scroll").getBoundingClientRect().top - 4;
}

function pendingNode(question) {
  const box = el("div", undefined, "turn open");
  const fold = el("div", undefined, "fold");
  fold.append(el("span", question, "q"));
  const answer = el("div", undefined, "answer pending");
  answer.setAttribute("role", "status");
  const dots = el("span", undefined, "dots");
  dots.append(el("i"), el("i"), el("i"));
  const label = el("span", "문의를 확인하고 있습니다");
  answer.append(dots, label);
  box.append(fold, answer);
  setTimeout(() => { label.textContent = "관련 규정을 찾아 답을 준비하고 있습니다"; }, 2000);
  return box;
}

async function send(question) {
  question = question.trim();
  if (app.busy || !question) return;
  showError("");
  if (question.length > app.maxInput) {
    showError(`${app.maxInput}자까지 입력할 수 있습니다. 지금은 ${question.length}자입니다.`);
    return;
  }
  const inTalk = !$("talk").hidden && app.conversation;
  const id = inTalk ? app.conversation.id : null;
  app.busy = true;
  $("send").disabled = $("new-question").disabled = true;
  $("question").value = "";
  count();
  placeComposer(true);
  if (!inTalk) {
    $("talk-title").textContent = question;
    $("turns").replaceChildren();
  } else {
    app.openTurns.clear();
    renderTurns(app.conversation);
  }
  $("turns").append(pendingNode(question));
  $("talk-scroll").scrollTop = $("talk-scroll").scrollHeight;
  try {
    const result = await api("/api/ask", { question, conversation_id: id });
    setRemaining(result.remaining);
    const onScreen = !$("view-ask").hidden;
    app.lastConversation = result.conversation.id;
    if (onScreen) {
      history.replaceState(null, "", "#ask/" + result.conversation.id);
      showConversation(result.conversation);
      markMenu("ask");
    }
    await loadState();
  } catch (err) {
    showError(err.message);
    $("question").value = question;
    count();
    if (inTalk) showConversation(app.conversation);
    else placeComposer(false);
  } finally {
    app.busy = false;
    $("send").disabled = $("new-question").disabled = false;
    if (!$("view-ask").hidden) $("question").focus({ preventScroll: true });
  }
}

async function openAsk(id) {
  if (app.busy) return;  // 답을 기다리는 화면을 그대로 둔다
  if (!id) {
    app.conversation = null;
    placeComposer(false);
    return;
  }
  showConversation(await api("/api/conversations/" + id));
}

// ---------------------------------------------------------------- 내 문의
function renderMine(conversations) {
  if (!conversations.length) {
    const empty = el("div", "아직 문의한 내용이 없습니다.", "empty");
    const go = el("a", "문의하러 가기", "button primary");
    go.href = "#ask";
    empty.append(el("br"), go);
    $("mine-list").replaceChildren(empty);
    return;
  }
  $("mine-list").replaceChildren(...conversations.map((c) => {
    const card = button(undefined, "card", () => { location.hash = "#ask/" + c.id; });
    const row = el("span", undefined, "row");
    row.append(el("span", c.status, "tag " + statusClass[c.status]), el("span", c.time.slice(5, 16).replace(/(\d+)-(\d+) /, "$1월 $2일 ")),
      el("span", "문답 " + c.count + "개"));
    card.append(row, el("span", c.title, "title"));
    return card;
  }));
}

// ---------------------------------------------------------------- 회사 규정
function renderRules() {
  const words = $("rule-search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  let total = 0;
  const nodes = [];
  for (const doc of app.rules) {
    const found = doc.clauses.filter((c) => words.every((w) => (c.id + " " + c.title + " " + c.body).toLowerCase().includes(w)));
    if (!found.length) continue;
    total += found.length;
    nodes.push(el("h2", doc.category), ...found.map((c) => clauseBox(c)));
  }
  $("rule-list").replaceChildren(...nodes);
  $("rule-count").textContent = total ? `${total}개 조항` : "찾는 조항이 없습니다. 다른 말로 검색하거나 HR 담당자에게 문의해 주세요.";
}

// ---------------------------------------------------------------- 처리함
function waited(item) {
  const minutes = Math.max(0, Math.floor((Date.now() / 1000 - item.epoch) / 60));
  if (minutes < 1) return "방금 접수";
  return minutes < 60 ? `${minutes}분 대기` : `${Math.floor(minutes / 60)}시간 ${minutes % 60}분 대기`;
}

async function renderInbox() {
  const { items } = await api("/api/inbox");
  for (const b of document.querySelectorAll(".filters button")) {
    b.setAttribute("aria-pressed", String(b.dataset.filter === app.filter));
  }
  const shown = items.filter((i) => !app.filter || i.status === app.filter);
  if (!shown.length) {
    $("inbox-list").replaceChildren(el("li", app.filter === "대기" ? "기다리는 문의가 없습니다." : "문의가 없습니다.", "empty"));
  } else {
    $("inbox-list").replaceChildren(...shown.map((item) => {
      const li = el("li");
      const card = button(undefined, "card", () => { location.hash = "#inbox/" + item.id; });
      card.setAttribute("aria-current", String(item.id === app.inboxId));
      const row = el("span", undefined, "row");
      const done = item.status === "처리 완료";
      row.append(el("span", done ? "완료" : "대기", "tag " + (done ? "done" : "waiting")),
        el("span", categoryName(item.category)), el("span", done ? clock(item.time) + " 접수" : waited(item)));
      card.append(row, el("span", item.question, "title"));
      li.append(card);
      return li;
    }));
  }
  document.querySelector(".desk").classList.toggle("reading", Boolean(app.inboxId));
}

async function renderDetail() {
  if (!app.inboxId) {
    $("detail").replaceChildren();
    return;
  }
  const id = app.inboxId;
  const item = await api("/api/inbox/" + id);
  const done = item.status === "처리 완료";
  const row = el("div", undefined, "info");
  row.append(el("span", categoryName(item.category)), el("span", "확신도 " + Math.round(item.confidence * 100) + "%"),
    el("span", item.route), el("span", item.time.slice(11, 16) + " 접수"));
  const back = el("a", "← 목록으로", "button back");
  back.href = "#inbox";
  const nodes = [back, el("span", done ? "완료" : "대기", "tag " + (done ? "done" : "waiting")),
    el("h2", item.question), row];
  if (item.rewritten !== item.question) nodes.push(el("p", "대화를 반영한 문의: " + item.rewritten, "muted"));
  nodes.push(el("h3", "넘어온 이유"), el("div", item.reason || "-", "box reason"),
    el("h3", "AI가 직원에게 안내한 답"), el("div", item.ai_answer, "box"), el("h3", "관련 규정"));
  if (item.clauses.length) nodes.push(...item.clauses.map((c) => clauseBox(c)));
  else nodes.push(el("p", "연결된 규정이 없습니다.", "muted"));

  nodes.push(el("h3", "답변 작성"));
  if (done) {
    const staff = el("div", undefined, "staff");
    staff.append(el("div", "보낸 답변 · " + clock(item.reply_time), "from"), el("div", item.reply, "text"));
    nodes.push(staff);
  } else {
    const form = el("form");
    const input = el("textarea");
    input.rows = 5;
    input.maxLength = 1000;
    input.required = true;
    input.placeholder = "직원에게 보낼 답변을 적어 주세요. 직원의 대화에 '담당자 답변'으로 보입니다.";
    input.setAttribute("aria-label", "담당자 답변");
    const submit = el("button", "답변 보내기", "button primary");
    form.append(input, submit);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      guard(async () => {
        submit.disabled = true;
        try {
          await api(`/api/inbox/${id}/reply`, { answer: input.value });
          await renderInbox();
          await renderDetail();
          await loadState();
        } finally {
          submit.disabled = false;
        }
      });
    });
    nodes.push(form);
  }

  const talk = el("details", undefined, "more");
  talk.append(el("summary", `앞선 대화 (${item.history.length}개)`));
  for (const m of item.history) talk.append(el("p", (m.role === "user" ? "직원: " : "안내: ") + m.content));
  if (!item.history.length) talk.append(el("p", "이 문의가 대화의 첫 문의입니다.", "muted"));
  const cases = el("details", undefined, "more");
  cases.append(el("summary", `비슷한 회시 사례 (${item.cases.length}건)`),
    el("p", "고용노동부 질의회시입니다. 오래된 해석일 수 있어 최신 법령 확인 필요", "muted"));
  for (const c of item.cases) {
    const d = el("details", undefined, "clause case");
    d.append(el("summary", `${c["제목"]} (회시일 ${c["회시일"]})`), el("div", "질의\n" + c["질의"], "body"),
      el("div", "회시\n" + c["회시"], "body"), el("div", "오래된 해석일 수 있어 최신 법령 확인 필요 · " + c["문서번호"], "basis"));
    cases.append(d);
  }
  nodes.push(talk, cases);
  if (app.inboxId === id) $("detail").replaceChildren(...nodes);
}

// ---------------------------------------------------------------- AI 연결
const chosenMode = () => document.querySelector('input[name="mode"]:checked').value;

function connectFields() {
  const mode = chosenMode();
  $("field-url").hidden = mode !== "local";
  $("field-key").hidden = $("field-model").hidden = mode === "default";
  $("connect-key-label").textContent = mode === "local" ? "API 키 (서버가 요구할 때만)" : "OpenAI API 키";
  $("connect-key").placeholder = mode === "openai" ? "sk-…" : "";
  $("connect-model").placeholder = mode === "local" ? "예: gemma3:12b" : "비워 두면 기본 모델";
  $("connect-save").textContent = mode === "default" ? "기본 연결로 바꾸기" : "확인하고 바꾸기";
}

function renderConnection() {
  const c = app.connection;
  $("connect-now").textContent = [modeName[c.mode], c.model || "키 없음", c.key_tail && "키 끝자리 " + c.key_tail,
    c.mode === "local" && c.url].filter(Boolean).join(" · ");
}

function openConnect() {
  document.querySelector(`input[name="mode"][value="${app.connection.mode}"]`).checked = true;
  $("connect-url").value = app.connection.mode === "local" ? app.connection.url : "";
  $("connect-model").value = app.connection.mode === "default" ? "" : app.connection.model;
  $("connect-key").value = $("connect-result").textContent = "";
  connectFields();
  renderConnection();
}

async function saveConnection() {
  const mode = chosenMode();
  $("connect-save").disabled = true;
  $("connect-result").textContent = mode === "default" ? "" : "연결을 확인하고 있습니다. 로컬 LLM은 1분쯤 걸릴 수 있습니다.";
  try {
    app.connection = await api("/api/connection",
      mode === "default" ? { mode } : { mode, key: $("connect-key").value, model: $("connect-model").value,
        url: mode === "local" ? $("connect-url").value : "" });
    $("connect-key").value = "";
    $("connect-result").textContent = "연결을 바꿨습니다. 이제 이 연결로 답합니다.";
    renderConnection();
    count();
  } catch (err) {
    $("connect-result").textContent = "바꾸지 못했습니다. " + err.message;
  } finally {
    $("connect-save").disabled = false;
    $("connect-result").scrollIntoView({ block: "nearest" });
  }
}

// ---------------------------------------------------------------- 화면 전환 (#ask/1, #mine, #rules, #inbox/2, #connect)
function markMenu(view) {
  for (const link of document.querySelectorAll(".menu")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

const VIEWS = ["ask", "mine", "rules", "inbox", "connect"];

async function route() {
  const [name, id] = location.hash.slice(1).split("/");
  const view = VIEWS.includes(name) ? name : "ask";
  for (const v of VIEWS) $("view-" + v).hidden = v !== view;
  markMenu(view);
  await guard(async () => {
    const state = await loadState();
    if (view === "ask") await openAsk(Number(id) || null);
    if (view === "connect") openConnect();
    if (view === "mine") renderMine(state.conversations);
    if (view === "rules") {
      app.rules = (await api("/api/rules")).documents;
      renderRules();
    }
    if (view === "inbox") {
      app.inboxId = Number(id) || null;
      await renderInbox();
      await renderDetail();
      $("view-inbox").scrollTop = 0;
    }
  });
}

// 메뉴의 '문의하기': 다른 화면에서 오면 보던 대화로, 대화 화면에서 누르면 첫 화면으로
document.querySelector('.menu[data-view="ask"]').addEventListener("click", (e) => {
  if (!$("view-ask").hidden || !app.lastConversation) return;
  e.preventDefault();
  location.hash = "#ask/" + app.lastConversation;
});
$("new-question").addEventListener("click", () => {
  app.lastConversation = null;
  location.hash = "#ask";
});
for (const b of document.querySelectorAll(".filters button")) {
  b.addEventListener("click", () => guard(async () => {
    app.filter = b.dataset.filter;
    app.inboxId = null;
    history.replaceState(null, "", "#inbox");
    await renderInbox();
    await renderDetail();
  }));
}
for (const r of document.querySelectorAll('input[name="mode"]')) r.addEventListener("change", connectFields);
$("connect-form").addEventListener("submit", (e) => {
  e.preventDefault();
  saveConnection();
});
$("rule-search").addEventListener("input", renderRules);
$("question").addEventListener("input", count);
$("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("composer").requestSubmit();
  }
});
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send($("question").value);
});

// 다른 탭에서 담당자가 답했을 수 있으므로 기다리는 대화는 가끔 다시 읽는다
async function refreshWaiting() {
  const c = app.conversation;
  if (document.hidden || app.busy || !c || $("view-ask").hidden || !c.turns.some((t) => t.status === "waiting")) return;
  const fresh = await api("/api/conversations/" + c.id);
  if (app.conversation !== c || JSON.stringify(fresh) === app.shown) return;
  app.conversation = fresh;
  if (fresh.replied_turn) app.openTurns.add(fresh.replied_turn);
  renderTurns(fresh);
  await loadState();
}
setInterval(() => refreshWaiting().catch(() => {}), 8000);
document.addEventListener("visibilitychange", () => refreshWaiting().catch(() => {}));

$("home-composer").append($("composer"));
window.addEventListener("hashchange", route);
route();
