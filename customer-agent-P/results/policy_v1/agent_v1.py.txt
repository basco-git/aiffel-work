"""직원 HR 문의 에이전트 (설계: AGENT_SPEC.md).

LangGraph: rewrite → classify → gate → (answer → verify) | ask_back | handoff
화면에서는 ask(문의, 대화 기록) 하나만 부른다.
대화 기록: [{"role": "user"|"assistant", "content": 글, "갈래": 되묻기 등(assistant만)}]
"""
import json
import re
import time
from functools import lru_cache
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

import llm
import router as R
from prompts import GUIDE_DETAIL

MODEL = "gpt-6-luna"
POLICY_DIR = R.ROOT / "data" / "policy" / "company"
DOCS = {"급여·복리후생": "pay_benefits.md", "근태·휴가·휴직": "attendance_leave.md",
        "인사제도·증명서": "hr_admin.md", "퇴사·퇴직금": "exit.md", "고충·징계": "grievance.md"}
INBOX = R.ROOT / "logs" / "inbox.jsonl"  # 담당자 처리함(실행 중 쌓이는 자료)
MIN_CONF = 0.7
UNCLEAR_CONF = 0.5  # 분류 기준 13번: 무엇을 묻는지 모르면 0.5 미만
MAX_ASK = 2
CONTACT = r"내선|[\w.]+@[\w.]+|\d{2,4}-\d{3,4}|[가-힣]{2,4} (?:사원|주임|대리|과장|차장|부장|매니저)(?![가-힣]*급)"
GRV_ANSWERABLE = {f"GRV-R{i}" for i in range(12, 17)}

# 고정 안내 문구
MSG_CHECK = "문의하신 내용은 담당자 확인이 필요하여 담당자에게 전달했습니다. 담당자가 확인한 뒤 답변드리겠습니다."
MSG_TRANSFER = "문의하신 내용은 HR 담당자의 확인이 필요하여 담당자에게 전달했습니다. 담당자가 확인한 뒤 답변드리겠습니다."
MSG_CONNECT = "개인 상황에 관한 상담이 필요하시면 HR 담당자에게 문의해 주십시오."


@lru_cache(maxsize=None)
def load_doc(category):
    """범주의 규정 문서 1개만 읽는다. 돌려주는 값: (파일 이름, 전문, {조항 번호: 본문})."""
    name = DOCS[category]
    text = (POLICY_DIR / name).read_text(encoding="utf-8")
    body = text.split("\n## 규정에 없는 사항")[0]
    clauses = {}
    for block in re.split(r"(?m)^(?=### )", body)[1:]:
        clauses[block.split()[1]] = block.strip()
    return name, text, clauses


# ---------------------------------------------------------------- 구조화 출력
class Rewritten(BaseModel):
    question: str = Field(description="혼자서도 뜻이 통하는 한 문장 문의")


class Gate(BaseModel):
    reason: str = Field(description="갈래를 고른 이유 한 문장")
    route: Literal["즉시 답변", "되묻기", "담당자 이관"]
    clauses: list[str] = Field(description="관련 조항 번호. 중요한 것부터 최대 3개. 없으면 빈 목록")
    unanswered: str = Field(description="즉시 답변일 때 담당자 확인이 필요한 부분. 없으면 빈 문자열")
    missing: str = Field(description="되묻기일 때 빠진 정보 하나. 아니면 빈 문자열")
    ask: str = Field(description="되묻기일 때 그 정보 하나를 묻는 정중한 합니다체 한 문장. 아니면 빈 문자열")
    connect: bool = Field(description="연결 안내가 필요한가")
    discipline_rule_question: bool = Field(description="징계 사유·종류·절차를 묻는 제도 문의인가")


class Answer(BaseModel):
    answer: str = Field(description="2~5문장, 정중한 합니다체")


REWRITE_SYSTEM = """직원과 HR 안내의 앞 대화를 보고, 이번 문의를 혼자서도 뜻이 통하는 한 문장으로 바꾼다.
- 앞 대화에서 빠진 대상·상황만 채운다. 대화에 없는 내용은 덧붙이지 않는다. 답하지 않는다.
- 이번 문의가 앞 대화와 무관하거나 이미 뜻이 통하면 그대로 쓴다.
- 앞 대화를 봐도 무엇인지 알 수 없으면 억지로 정하지 않는다.
"""

GATE_RULES = """직원 문의를 아래 회사 규정 문서에 비추어 처리 갈래를 정한다. 답은 쓰지 않는다. 범주는 이미 정해졌으므로 다시 고르지 않는다.

판단 순서
1. 무엇을 묻는지 몰라 조항을 고를 수 없으면 되묻기. 관련 조항이 "먼저 확인한다"고 정한 내용이 문의에 없을 때도 되묻기. 관련 조항으로 답할 수 있으면 용어가 조금 달라도 되묻지 않는다.
2. 아래에 해당하면 담당자 이관.
   - 이미 벌어진 분쟁이나 피해: 임금 미지급·오지급, 해고·권고사직·재계약 거절 통보, 일방적인 근로조건 변경, 본인이 징계 대상이 된 경우
   - 본인의 우울감·번아웃 같은 심리적 어려움을 호소하는 문의(임신·출산·질병 제도의 요건을 묻는 것은 제외)
   - 본인이 맺은 계약 내용이 회사 제도와 다르다고 하는 문의
   - 규정이 정한 범위를 벗어난 예외 승인 요청
   - 본인의 금액, 남은 일수, 가입 유형, 기록을 조회하거나 계산해야 답이 되는 문의. 제도 설명을 함께 물어도 이관한다.
   - 문서에 핵심 질문과 관련된 조항이 전혀 없거나, "규정에 없는 사항"에 있는 내용만 묻는 문의
3. 그 밖에 핵심 질문의 원칙·요건·절차·기준이 조항에 있으면 즉시 답변.
   - "제가", "팀원이"라고 묻더라도 규정으로 기준을 알려 줄 수 있으면 즉시 답변이다. 개인별 인정 여부나 금액은 답에서 확정하지 않고 담당자 확인으로 남기면 된다.
   - 질문의 일부만 조항에 있어도 핵심을 답할 수 있으면 즉시 답변이다. 조항에 없는 부분은 unanswered에 적는다. 반대로 핵심 질문의 답 자체가 unanswered에 들어가야 한다면 담당자 이관이다.

- unanswered: 즉시 답변일 때, 물었지만 조항에 없거나 담당자 확인이 필요한 부분. 없으면 빈 문자열.
- 연결 안내: 답은 하지만 본인의 건강·임신·유산, 퇴사 결정, 징계, 산재, 회사와의 이견처럼 상담이 필요할 때 예.
- discipline_rule_question: 징계의 사유·종류·절차라는 제도를 묻는 문의면 예. 특정 팀원의 일이 배경이어도 제도를 물으면 예. 묻는 사람 본인이 징계 대상이거나 출석 통지를 받았으면 아니요.
- 조항 번호: "ATT-R06"처럼 번호만, 답에 필요한 것을 최대 3개. 담당자 이관이어도 관련 조항이 있으면 적는다.
"""

ANSWER_SYSTEM = """직원의 HR 문의에 아래 조항만 근거로 답한다.
- 2~5문장, 정중한 합니다체. 묻는 것에 먼저 답한다.
- 질문과 관련된 조건, 기간, 금액, 한도, 예외, 신청 방법을 빠뜨리지 않는다. 직원이 모르면 손해를 볼 수 있는 내용(소멸, 한도, 제출 서류, 무급 여부, 거절됐을 때의 방법)은 묻지 않았어도 짧게 덧붙인다. 관련 없는 조항 내용은 넣지 않는다.
- 용어의 뜻이나 기준을 물으면 조항에 있는 정의와 기준을 구체적으로 쓴다.
- 문의에 나온 상황이 조항의 어느 조건에 해당하는지 분명하면 그 결론까지 쓴다. 경우에 따라 결과가 갈리면 각 경우를 모두 쓴다.
- [담당자 확인 부분]이 있으면 그 내용은 담당자에게 확인해 달라고 한 문장으로 안내한다.
- 조항과 문의에 없는 내용, 숫자, 담당자 이름, 연락처, 처리 기한을 지어내지 않는다. 숫자는 조항의 표기 그대로 쓰고 새로 계산하지 않는다.
- 조항 번호와 근거 법령 목록, 번호 매긴 목록은 쓰지 않는다.
- 본인의 금액·일수·승인 여부는 확정하거나 약속하지 않는다.
"""


# ---------------------------------------------------------------- 분류 (R6)
def classify_live(question):
    """R6: 세부 기준 + 조정용 정답 전체 예시."""
    data, _ = R.load_dev()
    system = R.with_examples(GUIDE_DETAIL, zip(data["문의"], data["정답 범주"]))
    out = R.llm_classify(llm.CLS_SPACE, system, question)
    return {"pred": out["pred"], "conf": out["conf"], "reason": out["reason"]}


# ---------------------------------------------------------------- 노드
class State(TypedDict, total=False):
    question: str
    history: list
    classifier: object
    query: str
    category: str
    conf: float
    route: str
    clauses: list
    connect: bool
    reason: str
    handoff_reason: str
    ask: str
    unanswered: str
    answer: str
    doc: str
    used: list
    check: str
    secs: float


def _call(state, space, system, user, schema):
    rec = llm.parse(space, MODEL, system, user, schema)
    state["secs"] = state.get("secs", 0.0) + rec["sec"]
    return rec["data"]


def rewrite(state):
    q = state["question"]
    if state.get("history"):
        talk = "\n".join(f"{'직원' if m['role'] == 'user' else 'HR'}: {m['content']}" for m in state["history"][-6:])
        d = _call(state, "rewrite", REWRITE_SYSTEM, f"[앞 대화]\n{talk}\n\n[이번 문의]\n{q}", Rewritten)
        q = d["question"] if d else q
    return {"query": q, "secs": state.get("secs", 0.0)}


def classify(state):
    out = (state.get("classifier") or classify_live)(state["query"])
    return {"category": out["pred"], "conf": out["conf"], "reason": out["reason"]}


def asked_count(state):
    return sum(1 for m in state.get("history") or [] if m.get("갈래") == "되묻기")


def gate(state):
    category = state["category"]
    if category == "OTHER" and state["conf"] < UNCLEAR_CONF and asked_count(state) < MAX_ASK:
        return {"route": "되묻기", "clauses": [], "connect": False, "reason": "무엇을 묻는지 알 수 없음",
                "ask": "어떤 업무나 제도에 대한 문의인지 조금 더 자세히 알려 주시겠습니까?"}
    if category == "OTHER":
        return {"route": "담당자 확인", "clauses": [], "connect": False, "handoff_reason": "HR 소관이 아닌 범주(OTHER)"}
    name, text, _ = load_doc(category)
    d = _call(state, "gate", f"{GATE_RULES}\n[규정 문서]\n{text}",
              f"범주: {category}\n직원 문의: {state['query']}", Gate)
    base = {"doc": name, "secs": state["secs"]}
    if d is None:
        return {**base, "route": "담당자 이관", "clauses": [], "connect": False, "handoff_reason": "갈래 판단 실패"}
    route, why = d["route"], ""
    # 번호 뒤에 제목을 붙여 적는 경우가 있어 번호만 남긴다
    d["clauses"] = list(dict.fromkeys(m[0] for m in (re.search(r"[A-Z]{2,3}-R\d+", c) for c in d["clauses"]) if m))
    if route == "담당자 이관":
        why = d["reason"]
    if state["conf"] < MIN_CONF and route != "되묻기":
        route, why = "담당자 이관", f"분류 확신도 {state['conf']:.2f} < {MIN_CONF}"
    connect = d["connect"]
    if category == "고충·징계":
        ok = (route == "즉시 답변" and d["discipline_rule_question"] and d["clauses"]
              and set(d["clauses"][:3]) <= GRV_ANSWERABLE)
        if ok:
            connect = True
        else:
            route, why = "담당자 이관", why or "고충·징계는 징계 제도 문의만 즉시 답변"
    if route == "되묻기":
        if asked_count(state) >= MAX_ASK:
            route, why = "담당자 이관", f"되묻기 {MAX_ASK}번 뒤에도 문의를 특정하지 못함"
    return {**base, "route": route, "clauses": d["clauses"][:3], "connect": connect and route == "즉시 답변",
            "reason": d["reason"], "handoff_reason": why, "ask": d["ask"] or d["missing"],
            "unanswered": d["unanswered"] if route == "즉시 답변" else ""}


def answer(state):
    _, _, clauses = load_doc(state["category"])
    used = [c for c in state["clauses"] if c in clauses]
    if not used or len(used) != len(state["clauses"]):
        return {"answer": "", "used": used}
    body = "\n\n".join(clauses[c] for c in used)
    d = _call(state, "answer", f"{ANSWER_SYSTEM}\n[조항]\n{body}", f"직원 문의: {state['query']}"
              + (f"\n[담당자 확인 부분] {state['unanswered']}" if state.get("unanswered") else ""), Answer)
    return {"answer": d["answer"] if d else "", "used": used, "secs": state["secs"]}


def numbers(text):
    text = re.sub(r"[A-Z]{2,3}-R\d+", " ", text)
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", text)}


def check_answer(state):
    """코드 검사. 문제가 없으면 빈 문자열."""
    _, _, clauses = load_doc(state["category"])
    missing = [c for c in state["clauses"] if c not in clauses]
    if not state["clauses"] or missing:
        return f"조항 없음: {', '.join(missing) or '선택 조항 없음'}"
    if not state.get("answer", "").strip():
        return "답이 비어 있음"
    source = " ".join([clauses[c].split("\n\n근거:")[0] for c in state["used"]] + [state["question"], state["query"]])
    extra = numbers(state["answer"]) - numbers(source)
    if extra:
        return f"근거에 없는 숫자: {', '.join(sorted(extra))}"
    # 담당자 이름·연락처는 규정에 없으므로 나오면 지어낸 것이다
    contact = [m for m in re.findall(CONTACT, state["answer"]) if m not in source]
    return f"근거에 없는 이름·연락처: {', '.join(contact)}" if contact else ""


def verify(state):
    problem = check_answer(state)
    if problem:
        return {"route": "담당자 이관", "check": problem, "handoff_reason": f"코드 검사 실패({problem})",
                "connect": False}
    text = state["answer"].strip()
    if state["connect"]:
        text += " " + MSG_CONNECT
    return {"answer": text, "check": ""}


def ask_back(state):
    return {"answer": state["ask"] or "어떤 내용을 말씀하시는지 조금 더 알려 주시겠습니까?"}


def handoff(state):
    msg = MSG_CHECK if state["route"] == "담당자 확인" else MSG_TRANSFER
    # 직원에게는 고정 문구만 보낸다. 검사에 걸린 답은 처리함에도 직원에게도 보내지 않는다.
    entry = {"시각": time.strftime("%Y-%m-%d %H:%M:%S"), "문의": state["question"], "바꾼 문의": state["query"],
             "범주": state["category"], "확신도": state["conf"], "갈래": state["route"],
             "이유": state.get("handoff_reason", ""), "관련 조항": state.get("clauses", [])}
    with llm._lock, INBOX.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"answer": msg}


def build():
    g = StateGraph(State)
    for name, fn in [("rewrite", rewrite), ("classify", classify), ("gate", gate), ("answer", answer),
                     ("verify", verify), ("ask_back", ask_back), ("handoff", handoff)]:
        g.add_node(name, fn)
    g.add_edge(START, "rewrite")
    g.add_edge("rewrite", "classify")
    g.add_edge("classify", "gate")
    g.add_conditional_edges("gate", lambda s: {"즉시 답변": "answer", "되묻기": "ask_back"}.get(s["route"], "handoff"),
                            ["answer", "ask_back", "handoff"])
    g.add_edge("answer", "verify")
    g.add_conditional_edges("verify", lambda s: "handoff" if s["check"] else END, ["handoff", END])
    g.add_edge("ask_back", END)
    g.add_edge("handoff", END)
    return g.compile()


GRAPH = build()


def ask(question, history=None, classifier=None):
    """화면에서 부르는 함수. classifier는 평가 때 교차검증 분류 결과를 넣는 데만 쓴다."""
    s = GRAPH.invoke({"question": question, "history": history or [], "classifier": classifier})
    return {
        "답": s["answer"], "범주": s["category"], "확신도": s["conf"], "갈래": s["route"],
        "조항 번호": s.get("clauses", []), "연결 안내": s.get("connect", False), "이유": s.get("reason", ""),
        "넘긴 이유": s.get("handoff_reason", ""), "바꾼 문의": s["query"],
        "문서": s.get("doc", ""), "답에 넣은 조항": s.get("used", []), "코드 검사": s.get("check", ""),
        "호출 시간": round(s.get("secs", 0.0), 2),
    }
