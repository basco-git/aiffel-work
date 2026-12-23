"""HR 문의 라우터: 데이터 읽기(조정용만), 캐시·비용 관리, 분류기 R1~R7.

설계는 data/EXPERIMENT_SPEC.md를 따른다. 프롬프트의 분류 기준은 prompts.py를 고치지 않고 가져온다.
"""
import hashlib
import io
import json
import re
import os
import threading
import time
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

import connection
from prompts import GUIDE_DETAIL

ROOT = Path(__file__).parent
EVALSET = ROOT / "data" / "devset_v4.csv"
CACHE_DIR = ROOT / "cache"
CACHE_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")  # 이 폴더의 .env를 먼저 읽는다
load_dotenv(ROOT.parent / "customer-agent" / ".env")
HAS_KEY = bool(os.environ.get("OPENAI_API_KEY"))
if not HAS_KEY:  # 화면의 'AI 연결'에서 넣은 키나 로컬 LLM으로는 쓸 수 있다
    print("OPENAI_API_KEY가 없습니다. .env에 넣거나 화면의 'AI 연결'에서 연결해 주세요.")
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY") or "missing", timeout=60, max_retries=3)

MODEL = "gpt-6-luna"
EMB_MODEL = "text-embedding-3-small"
CATS = ["급여·복리후생", "근태·휴가·휴직", "인사제도·증명서", "퇴사·퇴직금", "고충·징계", "OTHER"]

# 100만 토큰당 달러
PRICE_IN_HIT, PRICE_IN_MISS, PRICE_OUT = 0.01, 0.125, 0.50
EMB_PRICE = 0.02  # [미확인] 지시에 없는 단가. 비용을 낮게 잡지 않으려고 넣은 값
MAX_USD = 2.0


# ---------------------------------------------------------------- 데이터
def load_dev():
    """평가셋을 읽자마자 조정용만 남긴다. holdout 행은 이 함수 밖으로 나가지 않는다."""
    raw = EVALSET.read_bytes()
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    df = df[df["구분"] == "조정용"]
    df = df[df["갈래"] != "되묻기"]
    df = df[["시드", "문의", "정답 범주"]].reset_index(drop=True)
    assert df["정답 범주"].isin(CATS).all(), "알 수 없는 정답 범주가 있음"
    assert df["문의"].notna().all()
    return df, hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------- 캐시와 비용
_lock = threading.Lock()
_caches = {}
spent = 0.0


def _load_all():
    global spent
    for p in CACHE_DIR.glob("*.jsonl"):
        d = {}
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                d[rec["key"]] = rec
                spent += rec["usd"]
        _caches[p.stem] = d


_load_all()


def cached_call(space, request, call):
    """space(회차)와 요청 내용이 같으면 저장된 결과를 쓴다. 새로 부를 때는 비용 상한을 먼저 본다."""
    global spent
    key = hashlib.sha1(json.dumps(request, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache = _caches.setdefault(space, {})
    if key in cache:
        return cache[key]
    if spent >= MAX_USD:
        raise SystemExit(f"비용 상한 ${MAX_USD}에 닿아 멈춤")
    rec = {"key": key, **call()}
    with _lock:
        spent += rec["usd"]
        cache[key] = rec
        with (CACHE_DIR / f"{space}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def _usage(u):
    if u is None:
        return {"usage_missing": True, "in": 0, "hit": 0, "out": 0, "usd": 0.0}
    hit = u.input_tokens_details.cached_tokens
    usd = (hit * PRICE_IN_HIT + (u.input_tokens - hit) * PRICE_IN_MISS + u.output_tokens * PRICE_OUT) / 1e6
    return {"in": u.input_tokens, "hit": hit, "out": u.output_tokens, "usd": usd}


def parse(space, system, user, schema):
    if conn := connection.current.get():
        return connection.parse(conn, system, user, schema)
    request = {"model": MODEL, "system": system, "user": user, "schema": schema.model_json_schema()}

    def call():
        r = client.responses.parse(model=MODEL, text_format=schema,
                                   input=[{"role": "system", "content": system},
                                          {"role": "user", "content": user}])
        d = r.output_parsed
        return {"model": r.model, "data": d.model_dump() if d is not None else None, **_usage(r.usage)}

    return cached_call(space, request, call)


def decide(space, text):
    question = {"type": "choice", "name": "route", "instructions": GUIDE_DETAIL,
                "choices": [{"value": c} for c in CATS]}
    request = {"model": MODEL, "decision": question, "input": text}

    def call():
        r = client.decisions.create(model=MODEL, input=text, questions=[question])
        a = r.answers[0]
        probs = None if a.type == "refusal" else {p.value: p.probability for p in a.probabilities}
        return {"model": r.model, "data": probs, **_usage(r.usage)}

    return cached_call(space, request, call)


def embed(texts):
    """임베딩은 결정적이므로 회차 구분 없이 한 번만 부른다."""
    request = {"model": EMB_MODEL, "input": texts}

    def call():
        r = client.embeddings.create(model=EMB_MODEL, input=texts)
        tok = r.usage.total_tokens if r.usage else 0
        return {"model": r.model, "data": [d.embedding for d in r.data], "in": tok, "hit": 0, "out": 0,
                "usd": tok * EMB_PRICE / 1e6, "embedding": True}

    rec = cached_call("embedding", request, call)
    v = np.array(rec["data"], dtype=np.float64)
    return v / np.linalg.norm(v, axis=1, keepdims=True), rec


# ---------------------------------------------------------------- R1: 키워드 규칙
# LABEL_GUIDE 2절의 범주 설명만 보고 작성. 순서는 같은 절의 겹칠 때 우선순위를 따른다.
RULES = [
    (r"괴롭힘|성희롱|불이익|갈등|고충|징계|노동\s?조합|노조", "고충·징계"),
    (r"사직|퇴사|퇴직(?!\s?연금)|중간\s?정산|해고|재계약|실업\s?급여|전직\s?금지", "퇴사·퇴직금"),
    (r"재무|총무|보안|영업(?!\s?일)|주식|연락처|계정|장비|출입\s?카드|비밀번호|경비|IT", "OTHER"),
    (r"연차|휴가|근로\s?시간|선택\s?근무|재택|조기\s?퇴근|출산|육아|휴직|병가|산재", "근태·휴가·휴직"),
    (r"입사|인사\s?기록|증명서|평가|승진|교육|채용|전환\s?배치|겸업|취업\s?규칙|개인\s?정보|직무\s?발명|서약서", "인사제도·증명서"),
    (r"급여|월급|임금|수당|세금|4대\s?보험|퇴직\s?연금|복지\s?포인트|통신비|구내\s?식당|사내\s?카페|AI\s?구독|건강\s?검진|대출",
     "급여·복리후생"),
]


def rule_classify(q):
    for pattern, cat in RULES:
        m = re.search(pattern, q)
        if m:
            return {"pred": cat, "conf": 0.8, "reason": f"키워드: {m.group()}"}
    return {"pred": "OTHER", "conf": 0.3, "reason": "키워드 없음"}


# ---------------------------------------------------------------- R2~R6: LLM
class RouteDecision(BaseModel):
    reason: str = Field(description="직원이 최종적으로 얻으려는 답이 무엇인지 한 문장으로 쓴 근거")
    route: Literal["급여·복리후생", "근태·휴가·휴직", "인사제도·증명서", "퇴사·퇴직금", "고충·징계", "OTHER"]
    confidence: float = Field(ge=0, le=1, description="확신도(0~1)")


def with_examples(guide, pairs):
    lines = "\n".join(f"- {' '.join(q.split())} → {c}" for q, c in pairs)
    return f"{guide}\n[예시]\n{lines}\n"


def _answer(rec):
    d = rec["data"]
    if d is None:
        return {"pred": "OTHER", "conf": 0.0, "reason": "모델이 답하지 않음"}
    return {"pred": d["route"], "conf": d["confidence"], "reason": d["reason"]}


def llm_classify(space, system, q, user=None):
    rec = parse(space, system, user or f"직원 문의: {q}", RouteDecision)
    return {**_answer(rec), "recs": [rec]}


# ---------------------------------------------------------------- R7: 용건 나누기 + Decisions API + 재확인
class Issues(BaseModel):
    items: list[str] = Field(description="용건 목록. 더 중요하게 물은 것부터 순서대로")


SPLIT_SYSTEM = """직원이 HR 담당 부서에 보낸 문의에서 용건(직원이 답을 얻으려는 것)을 나눈다.
- 배경 설명은 용건이 아니다. 답 하나로 해결되는 내용은 나누지 않는다. 용건이 하나면 하나만 쓴다.
- 각 용건은 따로 읽어도 뜻이 통하게 원문의 표현과 필요한 맥락(퇴사 상황, 괴롭힘·갈등·불이익 호소 등)을 담은 한 문장으로 쓴다.
- 더 중요하게 물은 것부터 순서대로 쓴다.
- 원문에 없는 내용을 덧붙이지 않는다.
"""

# 낮을수록 먼저. LABEL_GUIDE의 우선순위(고충·징계 > 퇴사·퇴직금 > 그 밖의 HR > OTHER). 같으면 용건 순서.
PRIORITY = {"고충·징계": 0, "퇴사·퇴직금": 1, "급여·복리후생": 2, "근태·휴가·휴직": 2, "인사제도·증명서": 2, "OTHER": 3}


def issue_classify(space, q):
    split = parse(space, SPLIT_SYSTEM, f"직원 문의: {q}", Issues)
    recs = [split]
    items = (split["data"] or {}).get("items") or [q]
    results = []
    for item in items:
        dec = decide(space, item)
        recs.append(dec)
        ranked = sorted((dec["data"] or {}).items(), key=lambda x: -x[1])
        top, p1 = ranked[0] if ranked else (None, 0.0)
        p2 = ranked[1][1] if len(ranked) > 1 else 0.0
        res = {"item": item, "dec": top, "p1": p1, "p2": p2, "recheck": p1 < 0.7 or p2 >= 0.25}
        if res["recheck"]:
            cand = ", ".join(f"{c} {p:.2f}" for c, p in ranked[:2]) or "없음"
            user = (f"직원 문의: {q}\n이 중 분류할 용건: {item}\n"
                    f"1차 분류기의 후보와 확률: {cand}\n후보에 얽매이지 말고 분류할 용건의 범주를 다시 판단한다.")
            rec = parse(space, GUIDE_DETAIL, user, RouteDecision)
            recs.append(rec)
            res.update(_answer(rec))
        else:
            res.update(pred=top, conf=p1, reason=f"Decisions 확률 {p1:.2f}")
        results.append(res)
    best = min(results, key=lambda r: PRIORITY[r["pred"]])  # min은 같은 순위면 앞의 용건을 고른다
    return {"pred": best["pred"], "conf": best["conf"], "reason": best["reason"], "recs": recs,
            "용건수": len(results), "용건": " / ".join(r["item"] for r in results),
            "재확인": any(r["recheck"] for r in results),
            "대표_Decisions답": best["dec"], "대표_재확인": best["recheck"], "대표_1위확률": best["p1"]}
