"""모두몰 고객 응대 에이전트 (교안 섹션 6 + 변경 부탁하기 과제).

그래프: classify → gate → (answer | 안내 문장으로 종료)
- classify: 대회에서 쓴 라우터(gpt-5.6-terra + GUIDE_V2 + 정답 있는 문의 265건 예시)
- gate: 매뉴얼 7.2 이관 조건(반복 문의, 보상 요구, 강한 항의)을 먼저 보고, 그다음 확신도와 범위 밖을 본다.
        대상이 없는 짧은 문의는 범위 밖 안내 대신 무엇이 궁금한지 되묻는다(CLARIFY).
- answer: 분류된 유형에 필요한 매뉴얼 장만 읽고 1~3문장으로 답한다.

사용법: python agent.py "배송비 얼마예요?" ["다른 문의" ...]
"""
import re
import sys
from typing import Optional, TypedDict

import pandas as pd
from langgraph.graph import END, START, StateGraph

import router as R
from prompts import GUIDE_V2

ANSWER_MODEL = "gpt-5.6-terra"
CONF_THRESHOLD = 0.5   # LLM 확신도는 높게 적히는 편이라 교안 값 그대로 둔다


class AgentState(TypedDict, total=False):
    question: str
    route: str
    confidence: float
    reason: str
    action: str                 # HANDLE, ESCALATE, OUT_OF_SCOPE, CLARIFY
    escalate_reason: Optional[str]
    message: Optional[str]


# ---------------------------------------------------------------- classify
_d = R.load_data()
_examples = [(q, r) for q, r in pd.concat([_d["gold"], _d["hard"]])[["question", "route"]].values]
_classifier = R.make_llm_classifier(GUIDE_V2, _examples, model="gpt-5.6-terra", tag="sub")


def classify(state: AgentState) -> dict:
    out = _classifier(state["question"])
    return {"route": out["route"], "confidence": out["confidence"], "reason": out.get("reason", "")}


# ---------------------------------------------------------------- gate
# 매뉴얼 7.2: 답변 문장이 아니라 그래프 경로로 이관한다(교안의 '미감지 장애' 방지)
ESCALATION_RULES = [
    ("반복 문의", r"(세|네|다섯|3|4|5)\s?(번|번째)\s?(째\s?)?(문의|연락|전화|말씀|얘기|이야기)|몇\s?번(째)?(을|를)?\s?(문의|말씀|연락)|계속\s?(문의|연락)"),
    ("보상 요구", r"보상|배상|손해|피해\s?보상|위자료|소송|고소"),
    ("강한 항의", r"화가|어이없|장난\s?하|책임\s?지|소비자\s?(원|보호)|신고|최악|짜증|열받"),
]
SHORT_NO_TARGET = re.compile(r"^\W*(\S{1,4})\W*$")   # 공백 없는 4자 이하 한 단어("얼마요?", "배송", "저기요")


def gate(state: AgentState) -> dict:
    q = state["question"]
    for name, pattern in ESCALATION_RULES:
        if re.search(pattern, q):
            return {"action": "ESCALATE", "escalate_reason": name,
                    "message": "담당자가 확인 후 안내드릴 수 있도록 연결해 드리겠습니다. 지금까지 확인된 내용은 함께 전달해 두겠습니다."}
    if state["route"] == "OTHER" and SHORT_NO_TARGET.match(q):
        return {"action": "CLARIFY",
                "message": "어떤 상품이나 주문에 대해 궁금하신지 조금 더 자세히 알려 주시겠어요? 주문번호나 상품명을 함께 적어 주시면 바로 확인해 드리겠습니다."}
    if state["confidence"] < CONF_THRESHOLD:
        return {"action": "ESCALATE", "escalate_reason": "낮은 확신도",
                "message": "정확한 확인을 위해 상담원에게 연결해 드리겠습니다."}
    if state["route"] == "OTHER":
        return {"action": "OUT_OF_SCOPE",
                "message": "모두몰 고객센터에서 확인하기 어려운 문의입니다. 모두몰은 온라인 전용 쇼핑몰이며, 다른 사이트 주문이나 제조사 A/S는 해당 고객센터로 문의해 주세요."}
    return {"action": "HANDLE", "message": None}


# ---------------------------------------------------------------- answer
chapters = {}
for part in re.split(r"\n(?=## )", _d["manual"]):
    m = re.match(r"## (\d+)\. ", part)
    if m:
        chapters[m.group(1)] = part

CHAPTER_MAP = {"ORDER_PLACE": ["2"], "PRODUCT_INFO": ["3"], "SHIPPING": ["4"], "RETURN_REFUND": ["5", "6"]}
COMMON = ["0", "8"]   # 7장(이관)은 gate가 맡으므로 답변 노드에는 넣지 않는다


def build_context(route):
    return "\n\n".join(chapters[n] for n in COMMON + CHAPTER_MAP[route])


ANSWER_GUIDE = """너는 온라인 쇼핑몰 '모두몰'의 상담원이다. 아래 매뉴얼만 근거로 고객에게 답한다.

- 매뉴얼에 금액이나 기간이 적혀 있으면 그 값으로 답한다.
- 매뉴얼에 [어드민 조회]라고 표시된 값은 상품이나 주문마다 다르다. 값을 짐작하지 말고 확인이 필요하다고 안내하면서 상품명이나 주문번호를 묻는다.
- 매뉴얼에 없는 내용은 만들지 않는다.
- 상담원 연결·이관을 약속하지 않는다. 이관은 시스템이 따로 처리한다.
- 존댓말로 1~3문장만 쓴다.
"""


def answer(state: AgentState) -> dict:
    r = R.client.responses.create(
        model=ANSWER_MODEL,
        input=[{"role": "system", "content": ANSWER_GUIDE + "\n[매뉴얼]\n" + build_context(state["route"])},
               {"role": "user", "content": state["question"]}],
    )
    return {"message": r.output_text}


def build_agent():
    g = StateGraph(AgentState)
    g.add_node("classify", classify)
    g.add_node("gate", gate)
    g.add_node("answer", answer)
    g.add_edge(START, "classify")
    g.add_edge("classify", "gate")
    g.add_conditional_edges("gate", lambda s: "answer" if s["action"] == "HANDLE" else END, ["answer", END])
    g.add_edge("answer", END)
    return g.compile()


agent = build_agent()


def ask(question):
    s = agent.invoke({"question": question})
    why = f" / 이관 사유: {s['escalate_reason']}" if s.get("escalate_reason") else ""
    print(f"고객: {question}")
    print(f"  [{s['route']} / {s['action']} / 확신도 {s['confidence']:.2f}{why}]")
    print(f"  {s['message']}\n")
    return s


if __name__ == "__main__":
    questions = sys.argv[1:] or [
        "배송비 얼마예요?",
        "운동화는 얼마 이상 사야 무료배송이에요?",
        "사이즈가 안 맞아서 반품하고 싶은데 배송비는 누가 내나요?",
        "이 가디건 소재가 뭐예요?",
        "홍대점 오늘 몇 시까지 하나요?",
        "ㅇㅇ",
        "티셔츠를 받은 지 열흘 됐는데 반품할 수 있나요?",
        "주문한 지 일주일인데 아직도 안 왔어요. 벌써 세 번째 문의예요.",
        "세트에서 세 번째 상품만 따로 살 수 있나요?",
        "불량품 때문에 시간 버렸으니 보상해 주세요.",
    ]
    for q in questions:
        ask(q)
