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
RETRY = True  # 처음 고른 문서에 답이 없으면 다른 문서를 한 번 더 찾는다
MARK_SENT = "(담당자에게 전달하는 문의. 전달했다는 안내는 답 뒤에 자동으로 붙음)"
CONTACT = r"내선|[\w.]+@[\w.]+|\d{2,4}-\d{3,4}|[가-힣]{2,4} (?:사원|주임|대리|과장|차장|부장|매니저)(?![가-힣]*급|정보|증)"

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


class Clarify(BaseModel):
    ask: str = Field(description="무엇을 묻는지 확인하는 정중한 합니다체 한 문장")


class Gate(BaseModel):
    reason: str = Field(description="갈래를 고른 이유 한 문장")
    route: Literal["즉시 답변", "되묻기", "담당자 이관"]
    clauses: list[str] = Field(description="관련 조항 번호. 중요한 것부터 최대 4개. 없으면 빈 목록")
    unanswered: str = Field(description="즉시 답변일 때 담당자 확인이 필요한 부분. 없으면 빈 문자열")
    missing: str = Field(description="되묻기일 때 빠진 정보 하나. 아니면 빈 문자열")
    ask: str = Field(description="되묻기일 때 그 정보 하나를 묻는 정중한 합니다체 한 문장. 아니면 빈 문자열")
    connect: bool = Field(description="연결 안내가 필요한가")
    not_found: bool = Field(description="핵심 질문의 답이 이 문서에 없는가. 되묻기이거나 사람이 조치할 일이라 넘기는 것이면 아니요")


class Retry(BaseModel):
    category: Literal["급여·복리후생", "근태·휴가·휴직", "인사제도·증명서", "퇴사·퇴직금", "고충·징계", "없음"]


class Answer(BaseModel):
    answer: str = Field(description="첫 문단은 바로 답하고, 3가지 이상이면 - 목록. 정중한 합니다체")


class Dept(BaseModel):
    dept: Literal["재무부서", "총무부서", "IT부서", "보안부서", "영업부서", "고용센터", "국민건강보험공단", "없음"]


DEPT_SYSTEM = """HR 업무가 아닌 직원 문의를 처리할 곳을 고른다.
- 재무부서: 법인카드, 경비·출장비 정산, 예산, 세금계산서, 거래처 대금
- 총무부서: 회사 문서 보관·파기, 비품, 명함, 회의실, 차량·주차, 출장 예약, 출입카드, 시설, 우편, 행사, 방문객
- IT부서: 계정·이메일 발급과 오류, 비밀번호 분실, VPN, 프로그램, 장비, 네트워크, 시스템 장애
- 보안부서: 비밀번호·2단계 인증 관리 기준, 계정 공유, 개인 프로그램 설치가 되는지, 자료 반출, 외부 저장매체, 보안 사고, 피싱, 장비 분실·도난, CCTV, 기밀, 생성형 AI에 자료 입력, 메신저·SNS 사용
- 영업부서: 고객, 견적, 계약, 판매, 영업 담당자 찾기
- 고용센터: 퇴사한 뒤의 실업급여 금액·절차
- 국민건강보험공단: 퇴사한 뒤의 건강보험 전환·보험료
- 없음: 임직원 개인 연락처, 주식처럼 어느 곳에도 맞지 않는 문의
"""

REWRITE_SYSTEM = """직원과 HR 안내의 대화 전체를 읽고, 이번 문의를 혼자서도 뜻이 통하는 한 문장으로 바꾼다. 낱말이 아니라 대화의 흐름으로 뜻을 정한다. 뒤 단계는 이 문장만 보고 답한다.
- 앞 대화에서 빠진 대상·상황만 채운다. 대화에 없는 내용은 덧붙이지 않는다. 답하지 않는다.
- 이번 문의가 앞 대화와 무관하거나 이미 뜻이 통하면 그대로 쓴다.
- 앞 문의의 오타나 표현을 바로잡는 말이면, 고친 낱말로 **앞 문의 전체를 다시 쓴다**. HR이 낱말의 뜻을 되물은 뒤라면 특히 그렇다.
  예) 직원: "연챠 이월 돼요?" / HR: "'연챠'가 무엇인가요?" / 이번 문의: "연차를 잘못 썼어요" → "연차 이월이 되나요?" (연차를 잘못 사용했다는 뜻이 아니다)
  HR이 오타를 이미 알아듣고 답한 뒤에 하는 말도 같다. 직원이 앞에 쓴 글에 틀린 낱말이 있고 이번 말에 그 바른 낱말이 나오면, 회사 기록이 아니라 앞 글의 오타를 인정하는 말이다.
  예) 직원: "연챠 이월 돼요?" / HR: "연차는 이월되지 않습니다." / 이번 문의: "연차를 잘못 입력했네요" → "연차 이월이 되나요?"
  앞 글에 틀린 낱말이 없으면 회사 시스템의 기록을 잘못 넣었다는 말이다.
- 직원이 앞에서 밝힌 사정(직책, 임신, 수습, 입사·퇴사 시기 등)이 이번 답을 달라지게 하면, 여러 문답 전에 말했더라도 문장에 넣는다. 관계없는 사정은 넣지 않는다.
- 회사나 다른 사람에게서 겪은 일(거절, 눈치, 폭언, 미지급 등)을 말하면 제도를 묻는 문의로 바꾸지 말고 겪은 일 그대로 남긴다.
- HR의 되묻기에 짧게 답한 말이면, 그 답을 넣어 처음 문의를 완성한다.
- 앞 대화를 봐도 무엇인지 알 수 없으면 억지로 정하지 않는다.
"""

CLARIFY_SYSTEM = """직원의 말이 무엇을 묻는지 분명하지 않다. 뜻을 확인하는 질문을 한 문장으로 쓴다.
- 어느 부분을 모르겠는지 짚는다. 모르는 낱말이나 오타로 보이는 말이 있으면 그 말을 따옴표로 적고, 짐작되는 뜻이 있으면 하나만 들어 맞는지 묻는다.
- [앞 대화]가 있으면 HR이 이미 물은 것을 되풀이하지 않는다. 답을 하거나 규정을 추측하지 않는다.
"""

RETRY_SYSTEM = """직원 문의의 답을 처음 고른 규정 문서에서 찾지 못했다. 아래 다른 문서들의 조항 제목을 보고, 답이 있을 문서 하나를 고른다.
- 제목이 문의의 핵심 질문과 직접 맞을 때만 고른다. 낱말만 겹치거나 확실하지 않으면 "없음"을 고른다.
"""

GATE_RULES = """직원 문의를 아래 회사 규정 문서에 비추어 처리 갈래를 정한다. 답은 쓰지 않는다. 범주는 이미 정해졌으므로 다시 고르지 않는다.

판단 순서
1. 무엇을 묻는지 몰라 조항을 고를 수 없으면 되묻기. 관련 조항이 "먼저 확인한다"고 정한 내용이 문의에 없을 때도 되묻기. 관련 조항으로 답할 수 있으면 용어가 조금 달라도 되묻지 않는다.
2. 아래처럼 사람이 직접 조사하거나 조치해야 하는 일이면 담당자 이관. 안내할 조항이 있으면 함께 적는다.
   - [이 범주의 처리]에서 담당자 이관으로 정한 일
   - 본인의 우울감·번아웃 같은 심리적 어려움을 호소하는 문의
   - 규정이 정한 범위를 벗어난 예외 승인 요청
   - 핵심 질문의 답이 문서에 없는 문의. 주변 내용만 안내하고 "담당자에게 확인하라"고 끝내게 될 문의가 여기에 해당한다. 관련 조항이 있으면 함께 적는다
3. 그 밖에는 즉시 답변. 직원이 스스로 해결할 수 있게 하는 것이 목적이므로 조항으로 안내할 수 있으면 넘기지 않는다.
   - "제가", "팀원이"라고 물어도 제도, 기준, 절차, 계산 방법, 확인하는 곳을 알려 줄 수 있으면 즉시 답변이다.
   - 넓게 물어도("어떤 기준이 있나요?") 관련 조항이 있으면 주요 내용을 모아 답하는 즉시 답변이다.
   - 질문과 똑같은 문장이 없어도 조항의 기준을 대면 결론이 나오면 즉시 답변이다. 예) 제도가 없다고 적혀 있으면 "없다"가 답이고, 아직 생기지 않은 것은 쓸 수 없다는 것이 답이다.
   - 일부만 조항에 있어도 즉시 답변이다. 조항에 없는 부분은 unanswered에 적는다. 승인·심사 결과, 본인 금액·일수처럼 신청하거나 직접 조회하면 알게 되는 것은 적지 않는다.

- unanswered: 즉시 답변일 때, 물었지만 조항에 없거나 담당자 확인이 필요한 부분. 없으면 빈 문자열.
- 연결 안내: 답은 하지만 본인의 건강·임신·유산, 퇴사 결정, 징계, 산재, 회사와의 이견처럼 상담이 필요할 때 예.
- 조항 번호: "ATT-R06"처럼 번호만, 답에 필요한 것을 최대 4개. 담당자 이관이어도 관련 조항이 있으면 적는다.
"""

ANSWER_SYSTEM = """직원의 HR 문의에 아래 조항만 근거로 답한다.
- 정중한 합니다체. 첫 문단에서 묻는 것에 한두 문장으로 바로 답한다.
- 알려 줄 조건·기간·방법이 3가지 이상이면 첫 문단 뒤에 빈 줄을 두고 "- "로 시작하는 짧은 목록(한 줄에 하나, 최대 5줄)으로 쓴다. 2가지 이하이면 목록 없이 문장으로 쓴다. 목록 한 줄은 60자 안팎의 한 문장으로 쓰고, 묻지 않은 특례나 세부 요건은 빼되 특례가 있다는 사실만 짧게 알린다. 목록 뒤에는 문장을 덧붙이지 않는다.
- 질문과 관련된 조건, 기간, 금액, 한도, 예외, 신청 방법을 빠뜨리지 않는다. 직원이 모르면 손해를 볼 수 있는 내용(소멸, 한도, 제출 서류, 무급 여부, 거절됐을 때의 방법)은 묻지 않았어도 짧게 덧붙인다. 관련 없는 조항 내용은 넣지 않는다.
- 결론만 쓰지 말고 그 근거가 되는 기준(지급일, 금액, 기간, 요건)을 함께 밝힌다. 예) "월 60시간 미만이라 대상이 아닙니다"처럼 요건 전체를 알 수 있게 쓴다.
- 회사가 해 주는 일은 조건을 붙여 쓰고, 해 주겠다고 약속하지 않는다.
- 용어의 뜻이나 기준을 물으면 조항에 있는 정의와 기준을 구체적으로 쓴다.
- 문의에 나온 상황이 조항의 어느 조건에 해당하는지 분명하면 그 결론까지 쓴다. 경우에 따라 결과가 갈리면 각 경우를 모두 쓴다.
- [담당자 확인 부분]이 있으면 그 내용은 담당자에게 확인해 달라고 한 문장으로 안내한다. 조항에 답이 있는 내용까지 담당자에게 확인하라고 하지 않으며, 이 부분이 없으면 담당자 확인을 덧붙이지 않는다. 신청과 승인 절차가 조항에 있으면 그 절차만 안내한다.
- [담당자 확인 부분]이 "담당자에게 전달하는 문의"이면 담당자가 처리할 일이다. 직원이 지금 할 수 있는 일, 받을 수 있는 보호, 앞으로의 절차를 조항에서 골라 안내하고, "접수된", "이미 전달된", "담당자가 처리할 사항" 같은 말은 쓰지 않는다. 받을 수 있는 보호(불이익 금지, 거절할 수 있음 등)가 조항에 있으면 먼저 쓴다. 사실 여부를 판단하지 않는다.
- 회사는 "우리 회사"라고 쓴다. "귀사"라고 쓰지 않는다. 첫 문단에 쓴 내용을 목록에서 되풀이하지 않는다.
- 조항과 문의에 없는 내용, 숫자, 담당자 이름, 연락처, 처리 기한을 지어내지 않는다. 숫자는 조항의 표기 그대로 쓰고 새로 계산하지 않는다.
- 조항 번호, 근거 법령, 번호 매긴 목록, 굵은 글씨는 쓰지 않는다. "문서", "조항", "초안" 같은 내부 표현도 쓰지 않는다.
- 본인의 금액·일수·승인 여부는 확정하거나 약속하지 않는다.
- 문의에 오타로 보이는 낱말이 있어 다른 낱말로 이해했으면, 첫머리에 "'○○'을 '△△'으로 이해하고 안내드립니다."라고 밝힌다. 띄어쓰기나 줄임말, 뜻이 분명한 맞춤법 실수에는 쓰지 않는다.
"""


# ---------------------------------------------------------------- 범주별 처리
# 고른 범주의 지시만 프롬프트에 들어간다(judge, answer). 다른 범주의 지시와 규정 문서는 넣지 않는다.
HANDLING = {
    "급여·복리후생": {
        "gate": """- 담당자 이관: 본인이나 팀원의 임금·수당·퇴직연금이 안 들어왔거나, 모자라거나, 잘못 들어온 것 같다는 문의. 확인 방법을 함께 물어도 해당한다.
- 즉시 답변: 본인의 금액이나 가입 유형을 물으면 계산 방법이나 직접 확인하는 곳을 안내한다. 복지 제도의 금액, 한도, 신청 방법, 소멸 기준.""",
        "answer": """- 금액, 한도, 지급일, 소멸 여부를 빠뜨리지 않는다.
- 덜 지급된 돈은 "확인 결과 덜 지급된 것이 맞으면"처럼 조건을 붙인다. 본인이 받을 금액을 계산해 확정하지 않는다.""",
    },
    "근태·휴가·휴직": {
        "gate": """- 담당자 이관: 신청한 휴가·휴직을 거절당했거나 근무 조건이 일방적으로 바뀌어 해결이 필요한 문의.
- 즉시 답변: 일수를 물으면 계산 방법이나 확인하는 곳을 안내한다. 임신, 유산, 간병, 질병, 부상 같은 사정이 있어도 휴가·휴직·산재 제도를 묻는 것이면 즉시 답변이고 연결 안내를 예로 한다.""",
        "answer": """- 일수, 유급인지 무급인지, 신청 기한과 방법을 빠뜨리지 않는다.
- 휴가·휴직의 승인이나 산재 인정 여부를 확정하지 않는다.""",
    },
    "인사제도·증명서": {
        "gate": """- 담당자 이관: 근로계약과 다른 조건으로 일방적으로 바뀐 일의 해결, 규정에 없는 증명서나 서류의 발급 요청.
- 즉시 답변: 입사·평가·승진·교육·겸업·증명서의 기준과 신청 방법. 본인의 승진·평가 결과를 물으면 기준과 확인하는 곳을 안내한다. 관리자의 팀 운영 방법.""",
        "answer": """- 신청하는 곳, 승인하는 사람, 요건을 빠뜨리지 않는다.
- 승진·평가·승인 결과를 예측하지 않는다. 규정에 없는 증명서를 다른 증명서의 절차로 안내하지 않는다.""",
    },
    "퇴사·퇴직금": {
        "gate": """- 담당자 이관: 본인이 해고·권고사직·재계약 거절을 통보받은 일, 퇴직금이나 마지막 급여가 안 들어왔거나 모자란 일.
- 즉시 답변: 사직 절차와 철회, 퇴직금 요건과 계산 방법, 실업급여 조건. 간병이나 건강 때문에 퇴사를 고민하면 제도를 안내하는 즉시 답변이고 연결 안내를 예로 한다.""",
        "answer": """- 요건 전체(기간, 시간, 사유)와 기한을 함께 쓴다. 퇴사 결정을 권하지 않는다.
- 해고나 권고사직을 통보받은 직원에게는 거절할 수 있는지, 서면 통지 같은 보호 내용을 먼저 쓴다. 해고가 정당한지 판단하지 않는다.""",
    },
    "고충·징계": {
        "gate": """- 담당자 이관: 본인이 겪고 있는 괴롭힘·성희롱·폭언(고객·거래처 포함)·따돌림·보복·동료 갈등, 본인이 징계 대상이 된 경우. **신고 방법, 절차, 보호조치를 함께 물어도** 본인이 당한 일이 드러나면 담당자 이관이다. 방법은 조항에서 골라 함께 안내된다. 팀장이 팀원에게서 피해를 실제로 들은 경우도 이관이다.
- 즉시 답변: 겪은 일을 드러내지 않고 제도·신고 방법·절차를 묻거나, 관리자가 일반적인 대응 방법을 묻는 문의.""",
        "answer": """- 겪은 일을 호소하면 짧은 공감 한 문장으로 시작한다. 괴롭힘·성희롱·징계 사유에 해당하는지 판단하지 않는다.
- 날짜, 장소, 말과 행동을 적고 자료를 보관하는 방법, 비밀 유지, 신고나 진술을 이유로 한 불이익 금지가 조항에 있으면 꼭 넣는다.""",
    },
}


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
    first_category: str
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


def talk_text(history):
    """앞 대화 전체. 오래된 HR 답은 길면 앞부분만 남기고, 직원의 말은 줄이지 않는다."""
    lines = []
    for i, m in enumerate(history):
        text = m["content"]
        if m["role"] != "user" and i < len(history) - 2 and len(text) > 200:
            text = text[:200] + "…"
        lines.append(f"{'직원' if m['role'] == 'user' else 'HR'}: {text}")
    return "\n".join(lines)


def rewrite(state):
    q = state["question"]
    if state.get("history"):
        talk = talk_text(state["history"])
        d = _call(state, "rewrite", REWRITE_SYSTEM, f"[앞 대화]\n{talk}\n\n[이번 문의]\n{q}", Rewritten)
        q = d["question"] if d else q
    return {"query": q, "secs": state.get("secs", 0.0)}


def classify(state):
    out = (state.get("classifier") or classify_live)(state["query"])
    return {"category": out["pred"], "conf": out["conf"], "reason": out["reason"]}


def for_prompt(text):
    """근거 법령과 작성 메모는 모델에 주지 않는다. 답에 섞여 나오는 것을 막는다."""
    return re.sub(r"(?m)^(근거|> ).*\n?", "", text)


def asked_count(state):
    """바로 앞에서 연달아 되물은 횟수. 중간에 답을 했으면 다시 센다."""
    n = 0
    for m in reversed([m for m in state.get("history") or [] if m["role"] != "user"]):
        if m.get("갈래") != "되묻기":
            break
        n += 1
    return n


def judge(state, category):
    """고른 범주의 규정 문서 하나만 보고 갈래와 조항을 정한다."""
    name, text, _ = load_doc(category)
    return name, _call(state, "gate", f"{GATE_RULES}\n[이 범주의 처리]\n{HANDLING[category]['gate']}\n\n"
                       f"[규정 문서]\n{for_prompt(text)}",
                       f"범주: {category}\n직원 문의: {state['query']}", Gate)


def find_other(state, category):
    """처음 문서에 답이 없을 때, 다른 문서의 조항 제목만 보고 다시 찾을 범주를 고른다."""
    titles = "\n".join(f"[{c}] " + ", ".join(b.split("\n")[0].split(" ", 2)[-1] for b in load_doc(c)[2].values())
                       for c in DOCS if c != category)
    d = _call(state, "retry", f"{RETRY_SYSTEM}\n{titles}", f"직원 문의: {state['query']}", Retry)
    return d["category"] if d and d["category"] not in ("없음", category) else ""


def gate(state):
    category = state["category"]
    if category == "OTHER" and state["conf"] < UNCLEAR_CONF and asked_count(state) < MAX_ASK:
        before = f"[앞 대화]\n{talk_text(state['history'])}\n\n" if state.get("history") else ""
        d = _call(state, "clarify", CLARIFY_SYSTEM, f"{before}직원 문의: {state['query']}", Clarify)
        return {"route": "되묻기", "clauses": [], "connect": False, "reason": "무엇을 묻는지 알 수 없음",
                "secs": state["secs"],
                "ask": d["ask"] if d else "어떤 업무나 제도에 대한 문의인지 조금 더 자세히 알려 주시겠습니까?"}
    if category == "OTHER":
        d = _call(state, "dept", DEPT_SYSTEM, f"직원 문의: {state['query']}", Dept)
        if d and d["dept"] != "없음":
            return {"route": "부서 안내", "clauses": [], "connect": False, "ask": d["dept"], "secs": state["secs"],
                    "reason": f"HR이 아니라 {d['dept']}에서 처리하는 문의"}
        return {"route": "담당자 확인", "clauses": [], "connect": False, "handoff_reason": "HR 소관이 아닌 범주(OTHER)"}
    name, d = judge(state, category)
    first = ""
    if RETRY and d and d["not_found"] and d["route"] != "되묻기":
        other = find_other(state, category)
        if other:
            name2, d2 = judge(state, other)
            # 다른 문서에서 답을 찾았을 때만 범주를 바꾼다. 근거는 여전히 고른 범주 문서 하나만 쓴다
            if d2 and not d2["not_found"] and d2["clauses"]:
                first, category, name, d = category, other, name2, d2
    base = {"doc": name, "secs": state["secs"], "category": category, "first_category": first}
    if d is None:
        return {**base, "route": "담당자 이관", "clauses": [], "connect": False, "handoff_reason": "갈래 판단 실패"}
    route, why = d["route"], ""
    # 번호 뒤에 제목을 붙여 적는 경우가 있어 번호만 남긴다
    d["clauses"] = list(dict.fromkeys(m[0] for m in (re.search(r"[A-Z]{2,3}-R\d+", c) for c in d["clauses"]) if m))
    if route == "담당자 이관":
        why = d["reason"]
    # 답할 조항을 찾았으면 분류 확신도가 낮아도 넘기지 않는다
    if state["conf"] < MIN_CONF and route == "즉시 답변" and not d["clauses"]:
        route, why = "담당자 이관", f"분류 확신도 {state['conf']:.2f} < {MIN_CONF}"
    connect = d["connect"]
    if route == "되묻기":
        if asked_count(state) >= MAX_ASK:
            route, why = "담당자 이관", f"되묻기 {MAX_ASK}번 뒤에도 문의를 특정하지 못함"
    return {**base, "route": route, "clauses": d["clauses"][:4], "connect": connect and route == "즉시 답변",
            "reason": d["reason"], "handoff_reason": why, "ask": d["ask"] or d["missing"],
            "unanswered": d["unanswered"] if route == "즉시 답변" else MARK_SENT}


def answer(state):
    _, _, clauses = load_doc(state["category"])
    used = [c for c in state["clauses"] if c in clauses]
    if not used or len(used) != len(state["clauses"]):
        return {"answer": "", "used": used}
    body = "\n\n".join(for_prompt(clauses[c]).strip() for c in used)
    d = _call(state, "answer", f"{ANSWER_SYSTEM}\n[이 범주의 처리]\n{HANDLING[state['category']]['answer']}\n\n[조항]\n{body}", f"직원 문의: {state['query']}"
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
    source = " ".join([clauses[c].split("\n\n근거:")[0] for c in state["used"]] + [state["question"], state["query"]]
                      + [m["content"] for m in state.get("history") or [] if m["role"] == "user"])
    extra = numbers(re.sub(r"(?<!\d)1(?=년|인당|회당)", "", state["answer"])) - numbers(source)  # "연"을 "1년"으로 쓴 것은 허용
    if extra:
        return f"근거에 없는 숫자: {', '.join(sorted(extra))}"
    # 담당자 이름·연락처는 규정에 없으므로 나오면 지어낸 것이다
    contact = [m for m in re.findall(CONTACT, state["answer"]) if m not in source]
    return f"근거에 없는 이름·연락처: {', '.join(contact)}" if contact else ""


def verify(state):
    problem = check_answer(state)
    if state["route"] == "담당자 이관":  # 규정 안내를 먼저 하고 담당자에게 넘긴다. 안내에 문제가 있으면 고정 문구만 보낸다
        return {"answer": "" if problem else state["answer"].strip(), "check": "", "connect": False}
    if problem:
        return {"route": "담당자 이관", "check": problem, "handoff_reason": f"코드 검사 실패({problem})",
                "connect": False}
    text = state["answer"].strip()
    if state["connect"]:
        text += " " + MSG_CONNECT
    return {"answer": text, "check": ""}


def refer(state):
    return {"answer": f"{state['ask']}에 문의해 주세요."}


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
    guide = state.get("answer", "") if state["route"] == "담당자 이관" and not state.get("check") else ""
    return {"answer": f"{guide}\n\n{msg}" if guide else msg}


def build():
    g = StateGraph(State)
    for name, fn in [("rewrite", rewrite), ("classify", classify), ("gate", gate), ("answer", answer),
                     ("verify", verify), ("ask_back", ask_back), ("refer", refer), ("handoff", handoff)]:
        g.add_node(name, fn)
    g.add_edge(START, "rewrite")
    g.add_edge("rewrite", "classify")
    g.add_edge("classify", "gate")
    g.add_conditional_edges("gate", lambda s: "ask_back" if s["route"] == "되묻기" else "refer" if s["route"] == "부서 안내" else
                            "answer" if s["route"] == "즉시 답변" or s["clauses"] else "handoff",
                            ["answer", "ask_back", "refer", "handoff"])
    g.add_edge("answer", "verify")
    g.add_conditional_edges("verify", lambda s: "handoff" if s["route"] == "담당자 이관" else END, ["handoff", END])
    g.add_edge("ask_back", END)
    g.add_edge("refer", END)
    g.add_edge("handoff", END)
    return g.compile()


GRAPH = build()


def ask(question, history=None, classifier=None):
    """화면에서 부르는 함수. classifier는 평가 때 교차검증 분류 결과를 넣는 데만 쓴다."""
    s = GRAPH.invoke({"question": question, "history": history or [], "classifier": classifier})
    return {
        "답": s["answer"], "범주": s["category"], "확신도": s["conf"], "갈래": s["route"],
        "조항 번호": s.get("clauses", []), "연결 안내": s.get("connect", False), "이유": s.get("reason", ""),
        "넘긴 이유": s.get("handoff_reason", ""), "바꾼 문의": s["query"], "처음 범주": s.get("first_category") or s["category"],
        "문서": s.get("doc", ""), "답에 넣은 조항": s.get("used", []), "코드 검사": s.get("check", ""),
        "호출 시간": round(s.get("secs", 0.0), 2),
    }
