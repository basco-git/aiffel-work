"""모두몰 고객 문의 라우터: 데이터 준비, 분류기, 채점 도구.

교안(라우팅과 평가)의 구조를 따른다.
- 정답 있는 문의(193건)와 어려운 문의(72건)를 각각 조정용(dev)과 holdout으로 반씩 나눈다.
- 분류기는 question 한 문장만 입력으로 받는다(category 등 정답이 드러나는 열은 쓰지 않는다).
- API 호출 결과는 cache/에 저장해 같은 문의를 다시 부를 때 요금이 들지 않게 한다.
"""
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).parent
DATA = ROOT / "data"
CACHE_DIR = ROOT / "cache"
CACHE_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")
client = OpenAI(timeout=60, max_retries=3)

MODEL = "gpt-5.6-luna"          # LLM 분류 (교안 섹션 4)
DECISION_MODEL = "gpt-6-luna"   # Decisions API (교안 섹션 5)

ROUTES = ["ORDER_PLACE", "PRODUCT_INFO", "SHIPPING", "RETURN_REFUND", "OTHER"]


# ---------------------------------------------------------------- 데이터
def load_data():
    """정답 있는 문의, 어려운 문의, 매뉴얼을 읽고 dev/holdout으로 나눈다."""
    inq = pd.read_csv(DATA / "customer_inquiries.csv")
    ans = pd.read_csv(DATA / "routing_answers.csv")[["qa_id", "route", "split"]]
    gold = inq[["qa_id", "question"]].merge(ans, on="qa_id")
    gold["source"] = "inquiries"
    gold["hard_type"] = ""

    hard = pd.read_csv(DATA / "hard_cases.csv").rename(columns={"route_expected": "route"})
    hard = hard[["qa_id", "question", "route", "route_alt", "hard_type"]].copy()
    hard["route_alt"] = hard["route_alt"].fillna("")
    hard["source"] = "hard"

    # 교안과 같은 방법(유형 비율 유지, random_state=42)으로 반씩 나눈다
    g_dev, g_hold = train_test_split(gold, test_size=0.5, stratify=gold["route"], random_state=42)
    h_dev, h_hold = train_test_split(hard, test_size=0.5, stratify=hard["hard_type"], random_state=42)

    manual = (DATA / "policy_modumall.md").read_text(encoding="utf-8")
    return {
        "gold_dev": g_dev.reset_index(drop=True),
        "gold_hold": g_hold.reset_index(drop=True),
        "hard_dev": h_dev.reset_index(drop=True),
        "hard_hold": h_hold.reset_index(drop=True),
        "gold": gold,
        "hard": hard,
        "manual": manual,
    }


# ---------------------------------------------------------------- 캐시
_lock = threading.Lock()


def _cache_path(name):
    return CACHE_DIR / f"{name}.jsonl"


def _load_cache(name):
    p = _cache_path(name)
    out = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out[d["key"]] = d
    return out


def _append_cache(name, rec):
    with _lock:
        with _cache_path(name).open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def config_key(*parts):
    """프롬프트·선택지가 바뀌면 캐시가 섞이지 않도록 설정 내용으로 짧은 해시를 만든다."""
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]


# ---------------------------------------------------------------- 분류기: 규칙 (교안 베이스라인)
RULES = [
    (r"환불|반품|교환|취소|반송|수거|검품", "RETURN_REFUND"),
    (r"배송비|택배비|무료\s?배송|배송|택배|출고|도착|언제\s?(오|와)|어디쯤", "SHIPPING"),
    (r"주문할|구매할게|살게요|사고\s?싶|결제|주문\s?가능|구매\s?가능|낱개|따로|단품", "ORDER_PLACE"),
    (r"구성|포함|소재|재질|사이즈|치수|재고|정품|색상|품질|몇\s?(장|개)", "PRODUCT_INFO"),
    (r"매장|오프라인|지점|영업\s?시간|주차", "OTHER"),
]


def rule_classify(question):
    for pattern, route in RULES:
        if re.search(pattern, question):
            return {"route": route, "confidence": 0.8, "reason": "키워드"}
    return {"route": "OTHER", "confidence": 0.3, "reason": "키워드 없음"}


# ---------------------------------------------------------------- 분류기: LLM (구조화된 출력)
class RouteDecision(BaseModel):
    reason: str = Field(description="고객이 원하는 결과가 무엇인지 한 문장으로 쓴 근거")
    route: Literal["ORDER_PLACE", "PRODUCT_INFO", "SHIPPING", "RETURN_REFUND", "OTHER"]
    confidence: float = Field(ge=0, le=1, description="확신도. 두 유형 사이에서 애매하면 0.5 미만으로 낮춘다")


def make_llm_classifier(guide, examples=None, model=MODEL, tag="llm"):
    """guide(시스템 프롬프트)와 예시 문의 목록으로 LLM 분류기를 만든다.

    examples: [(question, route), ...]  프롬프트에 넣을 예시. 평가 묶음의 문의는 넣지 않는다.
    """
    examples = examples or []
    system = guide
    if examples:
        lines = "\n".join(f"- {q} → {r}" for q, r in examples)
        system += f"\n\n[예시]\n{lines}\n"
    key = config_key(tag, model, system)
    name = f"{tag}_{key}"
    cache = _load_cache(name)

    def classify(question):
        if question in cache:
            return cache[question]
        r = client.responses.parse(
            model=model,
            input=[{"role": "system", "content": system},
                   {"role": "user", "content": f"고객 문의: {question}"}],
            text_format=RouteDecision,
        )
        d = r.output_parsed
        if d is None:
            out = {"route": "OTHER", "confidence": 0.0, "reason": "모델이 답하지 않음"}
        else:
            out = {"route": d.route, "confidence": d.confidence, "reason": d.reason}
        rec = {"key": question, **out}
        cache[question] = rec
        _append_cache(name, rec)
        return rec

    classify.cache_name = name
    return classify


# ---------------------------------------------------------------- 분류기: Decisions API
def make_decision_classifier(instructions, choices, model=DECISION_MODEL, tag="dec"):
    key = config_key(tag, model, instructions, choices)
    name = f"{tag}_{key}"
    cache = _load_cache(name)

    def classify(question):
        if question in cache:
            return cache[question]
        r = client.decisions.create(
            model=model,
            input=question,
            questions=[{"type": "choice", "name": "route", "instructions": instructions, "choices": choices}],
        )
        a = r.answers[0]
        if a.type == "refusal":
            out = {"route": "OTHER", "confidence": 0.0, "reason": "고르지 않음", "probs": {}}
        else:
            probs = {p.value: p.probability for p in a.probabilities}
            out = {"route": a.choice, "confidence": a.confidence, "reason": "", "probs": probs}
        rec = {"key": question, **out}
        cache[question] = rec
        _append_cache(name, rec)
        return rec

    classify.cache_name = name
    return classify


# ---------------------------------------------------------------- 채점
def predict(classify, questions, workers=8):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(classify, questions))


def evaluate(classify, data, name, verbose=True):
    started = time.time()
    outs = predict(classify, list(data["question"]))
    res = data.copy()
    res["pred"] = [o["route"] for o in outs]
    res["confidence"] = [o["confidence"] for o in outs]
    res["reason"] = [o.get("reason", "") for o in outs]
    acc = accuracy_score(res["route"], res["pred"])
    f1 = macro_f1(res)
    if verbose:
        print(f"[{name}] {len(res)}건  정확도 {acc:.3f}  macro F1 {f1:.3f}  ({time.time() - started:.1f}초)")
    return res


def macro_f1(res):
    return f1_score(res["route"], res["pred"], labels=ROUTES, average="macro", zero_division=0)


def show_matrix(res):
    cm = confusion_matrix(res["route"], res["pred"], labels=ROUTES)
    short = ["ORDER", "PROD", "SHIP", "RETURN", "OTHER"]
    print(pd.DataFrame(cm, index=short, columns=short).to_string())


def show_misses(res, n=40):
    miss = res[res["pred"] != res["route"]]
    print(f"틀린 문의 {len(miss)}건")
    for _, r in miss.head(n).iterrows():
        extra = f" [{r['hard_type']}]" if r.get("hard_type") else ""
        print(f"  정답 {r['route']:13s} 예측 {r['pred']:13s} {r['confidence']:.2f} {r['question']}{extra}")
