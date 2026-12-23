"""HR 문의 접수 웹 데모 (FastAPI).

채점한 에이전트 코드는 고치지 않고 agent.ask만 부른다.
세션·대화·처리함은 서버 메모리에만 둔다(프로세스 1개로 실행해야 한다).

실행: uvicorn app:app --host 127.0.0.1 --port 8000
환경변수: OPENAI_API_KEY, LLM_ALLOW_LOCAL(PC에서 localhost LLM을 쓸 때만 1), MAX_INPUT_CHARS(300), SESSION_LIMIT(30), DAILY_LIMIT(300), MAX_CONCURRENT(4)
"""
import itertools
import logging
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sklearn.feature_extraction.text import TfidfVectorizer

import agent
import connection
import llm
import router as R

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
MAX_INPUT = int(os.getenv("MAX_INPUT_CHARS", "300"))
SESSION_LIMIT = int(os.getenv("SESSION_LIMIT", "30"))
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "300"))
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT", "4"))
MAX_REPLY = 1000
MAX_CUSTOM = 3           # 바꾼 연결로 동시에 처리하는 수. 느린 로컬 LLM이 기본 문의를 막지 않게 따로 센다
CHECK_LIMIT = 10         # 세션마다 연결을 확인할 수 있는 횟수
DAILY_CHECKS = 200       # 하루에 모든 방문자가 연결을 확인할 수 있는 횟수
SESSION_TTL = 2 * 60 * 60
MAX_SESSIONS = 500
MAX_BODY = 16 * 1024
MAX_CONVERSATIONS = 20
COOKIE = "sid"
KST = timezone(timedelta(hours=9))
log = logging.getLogger("uvicorn.error")


# ---------------------------------------------------------------- 방문자 문의를 디스크에 남기지 않기
class _Sink:
    """'폴더 / 파일 이름'을 항상 버리는 장치 파일로 바꾼다."""

    def __truediv__(self, name):
        return Path(os.devnull)


class _NoStore(dict):
    """새 호출 결과는 비용(usd)만 기억한다. 내용은 남기지 않고 캐시 적중도 없다."""
    _seq = itertools.count()

    def __setitem__(self, key, rec):
        super().__setitem__((key, next(self._seq)), {"usd": rec["usd"]})

    def __contains__(self, key):
        return False


def block_disk_writes():
    """실행 중인 객체만 바꾼다. 에이전트 소스는 그대로다."""
    agent.INBOX = Path(os.devnull)          # 담당자 처리함 파일(문의 원문)
    llm.AGENT_DIR = _Sink()                 # cache/agent/*.jsonl (바꾼 문의, 답)
    R.CACHE_DIR = _Sink()                   # cache/agent_cls.jsonl (분류 근거)
    llm._cache = _NoStore(llm._cache)       # 메모리에도 내용을 쌓지 않는다
    R._caches[llm.CLS_SPACE] = _NoStore(R._caches.get(llm.CLS_SPACE, {}))


block_disk_writes()


# ---------------------------------------------------------------- 주제별 예시 문의, 회시 사례
# 평가셋 문장을 쓰지 않고 새로 쓴 문장이다.
TOPICS = [
    {"icon": "wallet", "name": "급여·복리후생",
     "questions": ["월급날이 토요일이면 언제 들어와요?", "통신비 지원은 한 달에 얼마인가요?"]},
    {"icon": "calendar", "name": "근태·휴가·휴직",
     "questions": ["배우자가 곧 출산하는데 휴가를 며칠 쓸 수 있나요?", "금요일에는 근무시간이 얼마나 줄어드나요?"]},
    {"icon": "file", "name": "인사제도·증명서",
     "questions": ["재직증명서를 오늘 안에 받을 수 있을까요?", "이사했는데 인사기록 주소는 어디서 바꾸나요?"]},
    {"icon": "exit", "name": "퇴사·퇴직금",
     "questions": ["퇴사하려면 며칠 전에 알려야 하나요?", "퇴직금은 얼마나 일해야 받을 수 있어요?"]},
    {"icon": "heart", "name": "고충·상담",
     "questions": ["팀에서 괴롭힘을 겪고 있는데 어디에 알리면 되나요?", "징계 결과에 다시 심의를 요청할 수 있나요?"]},
]
CASES = pd.read_csv(ROOT / "data" / "source" / "moel_cases.csv", encoding="utf-8-sig").fillna("")
VECTORIZER = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), sublinear_tf=True)
CASE_MATRIX = VECTORIZER.fit_transform(CASES["질의제목"] + " " + CASES["질의제목"] + " " + CASES["질의"])


def similar_cases(text, category, k=3):
    """같은 범주의 사례 안에서만 고른다."""
    scores = (CASE_MATRIX @ VECTORIZER.transform([text]).T).toarray().ravel()
    scores = scores * (CASES["범주"] == category).to_numpy()
    return [{"제목": r["질의제목"], "회시일": str(r["회시일"]), "문서번호": str(r["문서번호"]),
             "질의": r["질의"], "회시": r["회시"]}
            for r in (CASES.iloc[i] for i in scores.argsort()[::-1][:k] if scores[i] > 0)]


# ---------------------------------------------------------------- 세션
class Session:
    def __init__(self):
        self.created = time.time()
        self.count = 0
        self.conversations = OrderedDict()  # 번호 -> {"turns", "history"(에이전트에 넘기는 기록), "last"}
        self.inbox = []
        self.ids = itertools.count(1)
        self.busy = threading.Lock()
        self.connection = None  # 방문자가 바꾼 AI 연결. 메모리에만 두고 세션과 함께 지운다
        self.checks = 0


_sessions = OrderedDict()
_sessions_lock = threading.Lock()


def get_session(request: Request, response: Response) -> Session:
    now = time.time()
    with _sessions_lock:
        while _sessions and now - next(iter(_sessions.values())).created > SESSION_TTL:
            _sessions.popitem(last=False)
        session = _sessions.get(request.cookies.get(COOKIE, ""))
        if session is None:
            while len(_sessions) >= MAX_SESSIONS:
                _sessions.popitem(last=False)
            sid, session = secrets.token_urlsafe(32), Session()
            _sessions[sid] = session
            https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
            response.set_cookie(COOKIE, sid, httponly=True, samesite="lax", secure=https, max_age=SESSION_TTL)
    return session


# ---------------------------------------------------------------- 사용 제한
_quota_lock = threading.Lock()
_quota = {"day": "", "count": 0, "checks": 0}
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)
_custom_slots = threading.BoundedSemaphore(MAX_CUSTOM)


def new_day():
    today = datetime.now(KST).date().isoformat()
    if _quota["day"] != today:
        _quota.update(day=today, count=0, checks=0)


@contextmanager
def slot(custom):
    slots = _custom_slots if custom else _slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "지금 문의가 몰려 있습니다. 잠시 후 다시 보내 주세요.")
    try:
        yield
    finally:
        slots.release()


def take_quota(session):
    if session.connection:  # 자기 키나 로컬 LLM이면 시연용 횟수·비용을 쓰지 않는다
        return
    if not R.HAS_KEY:
        raise HTTPException(503, "서버에 API 키가 없습니다. 'AI 연결'에서 키나 로컬 LLM 주소를 넣어 주세요.")
    with _quota_lock:
        new_day()
        if session.count >= SESSION_LIMIT:
            raise HTTPException(429, f"이 화면에서 보낼 수 있는 문의 {SESSION_LIMIT}회를 모두 사용했습니다.")
        if _quota["count"] >= DAILY_LIMIT:
            raise HTTPException(429, "오늘 시연에서 받을 수 있는 문의 수를 모두 사용했습니다. 내일 다시 이용해 주세요.")
        if llm.spent() >= llm.MAX_USD or R.spent >= R.MAX_USD:
            raise HTTPException(503, "시연 비용 한도에 도달해 지금은 문의를 받을 수 없습니다.")
        session.count += 1
        _quota["count"] += 1


# ---------------------------------------------------------------- 앱
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
                               "form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


@app.middleware("http")
async def guard(request: Request, call_next):
    response = None
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not request.headers.get("content-type", "").startswith("application/json"):
            response = JSONResponse({"detail": "잘못된 요청 형식입니다."}, status_code=415)
        elif not size.isdigit() or int(size) > MAX_BODY:
            response = JSONResponse({"detail": "요청이 너무 큽니다."}, status_code=413)
    if response is None:
        try:
            response = await call_next(request)
        except Exception as e:  # 오류 내용에는 문의나 키가 섞일 수 있어 종류만 남긴다
            log.error("처리 오류: %s", type(e).__name__)
            response = JSONResponse({"detail": "처리 중 오류가 났습니다. 잠시 후 다시 시도해 주세요."}, status_code=500)
    response.headers.update(HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "입력 형식이 올바르지 않습니다."}, status_code=422)


class Ask(BaseModel):
    question: str
    conversation_id: int | None = None


class Reply(BaseModel):
    answer: str


class Connect(BaseModel):
    mode: str
    key: str = ""
    url: str = ""
    model: str = ""


def now_text():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def clean(text, limit, what):
    text = text.strip()
    if not text:
        raise HTTPException(400, f"{what} 입력해 주세요.")
    if len(text) > limit:
        raise HTTPException(400, f"{limit}자까지 입력할 수 있습니다. 지금은 {len(text)}자입니다.")
    return text


@contextmanager
def locked(session):
    """한 세션의 대화·처리함은 한 번에 한 요청만 바꾼다."""
    if not session.busy.acquire(blocking=False):
        raise HTTPException(409, "이전 요청을 처리하는 중입니다. 잠시 후 다시 시도해 주세요.")
    try:
        yield
    finally:
        session.busy.release()


# ---------------------------------------------------------------- 규정
def public_basis(basis):
    """근거 줄에서 작성 메모('사용자 결정', '사용자 확인 전')를 뺀다."""
    parts = basis.strip().replace("(사용자 확인 전)", "").split(",")
    return ",".join(p for p in parts if "사용자" not in p).strip()


def all_rules():
    """규정 파일을 부를 때마다 읽는다(load_doc의 기억을 거치지 않음). '규정에 없는 사항'과 머리 메모는 빠진다."""
    out = []
    for category in agent.DOCS:
        clauses = []
        for clause_id, block in agent.load_doc.__wrapped__(category)[2].items():
            head, _, rest = block.split("\n## ")[0].partition("\n")
            body, _, basis = rest.strip().partition("\n근거:")
            clauses.append({"id": clause_id, "title": head.removeprefix("###").strip().removeprefix(clause_id).strip(),
                            "body": body.strip(), "basis": public_basis(basis)})
        out.append({"category": category, "clauses": clauses})
    return out


def clause_map():
    return {c["id"]: c for doc in all_rules() for c in doc["clauses"]}


# ---------------------------------------------------------------- 화면에 보낼 모양
def employee_reason(turn, clauses):
    """직원 화면에는 내부 용어(갈래 이름, 조항 번호) 대신 쉬운 말을 보인다."""
    reason = turn["reason"]
    if turn["check_failed"]:
        return "자동 검사를 통과하지 못해 담당자가 확인합니다."
    if turn["category"] == "OTHER" and turn["item"]:
        return "HR 담당 업무가 아닌 문의로 보여 담당자가 확인합니다."
    if reason.startswith("분류 확신도"):
        return "문의의 분야를 확실히 판단하기 어려워 담당자가 확인합니다."
    if reason.startswith("고충·징계는"):
        return "고충·징계와 관련된 개인 사안은 담당자가 직접 확인합니다."
    if reason.startswith("되묻기"):
        return "문의 내용을 특정하기 어려워 담당자가 확인합니다."
    reason = re.sub(r"([A-Z]{2,3}-R\d+)( 규정| 조항)?",
                    lambda m: f"'{clauses[m[1]]['title']}' 규정" if m[1] in clauses else m[0],
                    reason)
    for old, new in [("즉시 답변", "바로 안내"), ("담당자에게 이관", "담당자에게 전달"), ("담당자 이관", "담당자 전달"),
                     ("이관", "담당자에게 전달"), ("되묻기", "추가 확인"), ("되묻", "다시 여쭤")]:
        reason = reason.replace(old, new)
    return reason


def split_answer(text, category="", several=False):
    """답 글을 화면에 보일 [{"lead": 답변, "detail": 부연 설명}]으로 나눈다. 글 자체는 바꾸지 않는다.

    첫 문장이 답변이다. "네."처럼 짧으면 다음 문장까지, 공감·오타 안내로 시작하면 그다음 문장까지 답변에 넣는다.
    고충·징계는 첫 문단 전체가 답변이다. several(용건이 둘 이상)이면 목록이 아닌 문단마다 새 답변으로 본다.
    """
    body, connect = text.strip(), ""
    for msg in (agent.MSG_TRANSFER, agent.MSG_CHECK):  # 전달 안내는 화면의 '담당자 확인 중' 상자가 대신한다
        if body.endswith(msg) and body != msg:
            body = body[:-len(msg)].strip()
    if body.endswith(agent.MSG_CONNECT) and body != agent.MSG_CONNECT:
        body, connect = body[:-len(agent.MSG_CONNECT)].strip(), agent.MSG_CONNECT
    parts = []
    for para in filter(None, (p.strip() for p in re.split(r"\n\s*\n", body))):
        if parts and (not several or para.startswith("-")):
            parts[-1]["detail"].append(para)
            continue
        first, _, rest = para.partition("\n")
        sentences = re.split(r"(?<=[다요네까죠][.?!])\s+", first)
        n = 1
        if category == "고충·징계" or para in (agent.MSG_TRANSFER, agent.MSG_CHECK):
            n = len(sentences)
        while n < len(sentences) and (len(sentences[n - 1]) < 12
                                      or re.search(r"(시겠습니다|상황이겠습니다|안내드립니다)\.$", sentences[n - 1])):
            n += 1
        parts.append({"lead": " ".join(sentences[:n]), "detail": [t for t in (" ".join(sentences[n:]), rest) if t]})
    if connect:
        parts[-1]["detail"].append(connect)
    return [{"lead": p["lead"], "detail": "\n\n".join(p["detail"])} for p in parts]


def turn_view(session, turn, clauses):
    item = next((i for i in session.inbox if i["id"] == turn["item"]), None)
    return {"id": turn["id"], "question": turn["question"], "time": turn["time"], "answer": turn["answer"],
            "parts": split_answer(turn["answer"], turn["category"], turn["several"]),
            "category": turn["category"], "confidence": turn["confidence"], "handed": item is not None,
            "need_info": turn["route"] == "되묻기", "reason": employee_reason(turn, clauses),
            "clauses": [clauses[c] for c in turn["clauses"] if c in clauses],
            "status": None if item is None else "waiting" if item["status"] == "대기" else "replied",
            "reply": item["reply"] if item else "", "reply_time": item["reply_time"] if item else "",
            "choices": turn["route"] == "즉시 답변" and item is None and not turn["resolved"],
            "resolved": turn["resolved"]}


def conversation_status(session, cid):
    conv = session.conversations[cid]
    if any(i["conversation_id"] == cid and i["status"] == "대기" for i in session.inbox):
        return "담당자 확인 중"
    if conv["last"] == "reply":
        return "담당자 답변 도착"
    if conv["turns"][-1]["route"] == "되묻기":
        return "추가 정보 필요"
    return "답변 완료"


def conversation_view(session, cid):
    conv = session.conversations.get(cid)
    if conv is None:
        raise HTTPException(404, "대화를 찾지 못했습니다.")
    clauses = clause_map()
    return {"id": cid, "title": conv["turns"][0]["question"], "status": conversation_status(session, cid),
            "replied_turn": conv["replied_turn"] if conv["last"] == "reply" else None,
            "turns": [turn_view(session, t, clauses) for t in conv["turns"]]}


def remaining(session):
    return max(0, SESSION_LIMIT - session.count)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.get("/api/state")
def state(session: Session = Depends(get_session)):
    conversations = [{"id": cid, "title": c["turns"][0]["question"], "time": c["updated"], "count": len(c["turns"]),
                      "status": conversation_status(session, cid)}
                     for cid, c in list(session.conversations.items())]
    return {"topics": TOPICS, "max_input": MAX_INPUT, "remaining": remaining(session),
            "connection": connection_view(session), "conversations": sorted(conversations, key=lambda c: (c["time"], c["id"]), reverse=True),
            "waiting": sum(1 for i in session.inbox if i["status"] == "대기")}


def connection_view(session):
    """키는 끝 4자리만 보낸다."""
    base = {"mode": "default", "model": agent.MODEL if R.HAS_KEY else "", "key_tail": "", "url": ""}
    return session.connection.view() if session.connection else base


@app.post("/api/connection")
def connect(body: Connect, session: Session = Depends(get_session)):
    """이 브라우저 세션의 AI 연결을 바꾼다. 한 번 불러 보고 성공했을 때만 바꾼다."""
    with locked(session):
        if body.mode == "default":
            session.connection = None
            return connection_view(session)
        try:
            conn = connection.make(body.mode, body.key, body.url, body.model, agent.MODEL)
            with slot(True):
                with _quota_lock:
                    new_day()
                    if session.checks >= CHECK_LIMIT or _quota["checks"] >= DAILY_CHECKS:
                        raise HTTPException(429, "연결을 확인할 수 있는 횟수를 모두 사용했습니다.")
                    session.checks += 1
                    _quota["checks"] += 1
                connection.check(conn)
        except connection.Problem as e:
            raise HTTPException(400, str(e)) from None
        session.connection = conn
        return connection_view(session)


@app.get("/api/rules")
def rules():
    return {"documents": all_rules()}


@app.get("/api/conversations/{cid}")
def conversation(cid: int, session: Session = Depends(get_session)):
    return conversation_view(session, cid)


@app.post("/api/ask")
def ask(body: Ask, session: Session = Depends(get_session)):
    question = clean(body.question, MAX_INPUT, "문의를")
    with locked(session):
        cid = body.conversation_id
        conv = session.conversations.get(cid)
        if cid is not None and conv is None:
            raise HTTPException(404, "대화를 찾지 못했습니다. 새 문의로 시작해 주세요.")
        if conv is None and len(session.conversations) >= MAX_CONVERSATIONS:
            raise HTTPException(429, f"대화는 {MAX_CONVERSATIONS}개까지 만들 수 있습니다. 내 문의에서 이어서 물어봐 주세요.")
        with slot(session.connection):
            take_quota(session)
            token = connection.current.set(session.connection)
            try:
                out = agent.ask(question, list(conv["history"]) if conv else [])
            except connection.Problem as e:
                raise HTTPException(502, str(e)) from None
            except (Exception, SystemExit) as e:  # 비용 상한은 SystemExit으로 올라온다
                log.error("에이전트 오류: %s", type(e).__name__)
                raise HTTPException(503, "답을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.") from None
            finally:
                connection.current.reset(token)
        if conv is None:
            cid = next(session.ids)
            conv = {"turns": [], "history": [], "last": "turn", "replied_turn": None, "updated": ""}
            record(session, cid, conv, question, out)
            session.conversations[cid] = conv
        else:
            record(session, cid, conv, question, out)
        return {"conversation": conversation_view(session, cid), "remaining": remaining(session)}


def to_inbox(session, cid, conv, turn, reason, history):
    item = {"id": next(session.ids), "conversation_id": cid, "turn_id": turn["id"], "epoch": time.time(),
            "time": now_text(), "reason": reason, "status": "대기", "reply": "", "reply_time": "", "history": history}
    session.inbox.append(item)
    turn["item"] = item["id"]


def record(session, cid, conv, question, out):
    route = out["갈래"]
    handed = route in ("담당자 이관", "담당자 확인")
    check_failed = bool(out.get("코드 검사"))
    if check_failed:  # 검사에 걸린 답의 내용은 화면에 옮기지 않는다
        reason = "자동 검사를 통과하지 못해 담당자에게 넘겼습니다."
    else:
        reason = (out.get("넘긴 이유") if handed else "") or out.get("이유") or ""
    turn = {"id": next(session.ids), "question": question, "rewritten": out["바꾼 문의"], "time": now_text(),
            "answer": out["답"], "category": out["범주"], "confidence": round(float(out["확신도"]), 2),
            "route": route, "reason": reason, "check_failed": check_failed, "several": len(out.get("나눈 용건") or []) > 1,
            "clauses": list(out.get("조항 번호", [])), "item": None, "resolved": False}
    if handed:
        to_inbox(session, cid, conv, turn, reason, list(conv["history"]))
    conv["turns"].append(turn)
    conv["history"] += [{"role": "user", "content": question},
                        {"role": "assistant", "content": out["답"], "갈래": route}]
    conv.update(last="turn", updated=turn["time"])


def find_turn(session, cid, turn_id):
    conv = session.conversations.get(cid)
    for turn in conv["turns"] if conv else []:
        if turn["id"] == turn_id:
            return conv, turn
    raise HTTPException(404, "문의를 찾지 못했습니다.")


def open_choice(session, cid, turn_id):
    conv, turn = find_turn(session, cid, turn_id)
    if turn["route"] != "즉시 답변" or turn["item"] or turn["resolved"]:
        raise HTTPException(409, "이미 처리한 답변입니다.")
    return conv, turn


@app.post("/api/conversations/{cid}/turns/{turn_id}/forward")
def forward(cid: int, turn_id: int, session: Session = Depends(get_session)):
    """즉시 답변으로 해결되지 않은 직원이 직접 담당자 확인을 요청한다."""
    with locked(session):
        conv, turn = open_choice(session, cid, turn_id)
        history = conv["history"]
        to_inbox(session, cid, conv, turn, "직원이 답변을 본 뒤 담당자 확인을 요청했습니다.", list(history))
        history.append({"role": "assistant", "content": "담당자에게 접수했습니다. 담당자가 확인한 뒤 답변드리겠습니다."})
        conv.update(last="turn", updated=now_text())
        return conversation_view(session, cid)


@app.post("/api/conversations/{cid}/turns/{turn_id}/resolve")
def resolve(cid: int, turn_id: int, session: Session = Depends(get_session)):
    with locked(session):
        _, turn = open_choice(session, cid, turn_id)
        turn["resolved"] = True
        return conversation_view(session, cid)


def item_view(session, item, clauses):
    _, turn = find_turn(session, item["conversation_id"], item["turn_id"])
    return {"id": item["id"], "time": item["time"], "epoch": item["epoch"], "status": item["status"],
            "question": turn["question"], "rewritten": turn["rewritten"], "category": turn["category"],
            "confidence": turn["confidence"], "route": turn["route"], "reason": item["reason"],
            "ai_answer": turn["answer"], "reply": item["reply"], "reply_time": item["reply_time"],
            "clauses": [clauses[c] for c in turn["clauses"] if c in clauses]}


@app.get("/api/inbox")
def inbox(session: Session = Depends(get_session)):
    clauses = clause_map()
    return {"items": [item_view(session, i, clauses) for i in reversed(list(session.inbox))]}


def find_item(session, item_id):
    for item in session.inbox:
        if item["id"] == item_id:
            return item
    raise HTTPException(404, "문의를 찾지 못했습니다.")


@app.get("/api/inbox/{item_id}")
def inbox_detail(item_id: int, session: Session = Depends(get_session)):
    item = find_item(session, item_id)
    view = item_view(session, item, clause_map())
    return {**view, "history": item["history"],
            "cases": similar_cases(f"{view['question']} {view['rewritten']}", view["category"])}


@app.post("/api/inbox/{item_id}/reply")
def reply(item_id: int, body: Reply, session: Session = Depends(get_session)):
    answer = clean(body.answer, MAX_REPLY, "답변을")
    with locked(session):
        item = find_item(session, item_id)
        if item["status"] != "대기":
            raise HTTPException(409, "이미 처리한 문의입니다.")
        item.update(status="처리 완료", reply=answer, reply_time=now_text())
        conv = session.conversations[item["conversation_id"]]
        conv["history"].append({"role": "assistant", "content": answer})
        conv.update(last="reply", replied_turn=item["turn_id"], updated=item["reply_time"])
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
