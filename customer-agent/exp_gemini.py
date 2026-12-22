"""실험 10: 제미나이 무료 등급 교차검증(묶음 호출). 제출하지 않는다.

사용법: python -u exp_gemini.py <모델> <v2|v5> <회차>
무료 등급은 분당 약 5번만 부를 수 있어 문의 18건을 한 번에 묻는다. 예시는 채점 조각을 뺀 나머지 4조각이다.
끝난 묶음은 캐시에 남아, 한도에 걸려 멈춰도 같은 명령으로 이어서 돌린다.
판단 기준(실행 전에 정함): 1회 오답 8건 이하일 때만 반복, 3회 평균 8건 이하이면 채택 후보.
"""
import os
import random
import sys
import time

import pandas as pd
from openai import APIConnectionError, InternalServerError, OpenAI, RateLimitError
from pydantic import BaseModel

import router as R
from exp_big import GUIDES, system_prompt
from exp_cv import data, folds

SIZE = 18
GAP = 13  # 초. 분당 5번 이하로 맞춘다


class Item(BaseModel):
    no: int
    reason: str
    route: R.RouteDecision.model_fields["route"].annotation


class Batch(BaseModel):
    items: list[Item]


NOTE = ("\n[입력 형식]\n서로 관계없는 고객 문의 여러 건이 번호와 함께 주어진다. 다른 문의를 앞 대화로 여기지 말고 "
        "한 건씩 따로 판단해, 번호마다 고객이 원하는 결과(reason)와 유형(route)을 하나씩 낸다.\n")
model, ver, rnd = sys.argv[1:4]
client = OpenAI(api_key=os.environ["GEMINI_API_KEY"].strip(), timeout=90, max_retries=0,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
last = 0.0


def ask(system, qs):
    global last
    limited = 0
    for n in range(6):
        time.sleep(max(0, last + GAP - time.time()))
        last = time.time()
        try:
            out = client.chat.completions.parse(
                model=model, response_format=Batch,
                messages=[{"role": "system", "content": system + NOTE},
                          {"role": "user", "content": "\n".join(f"{i}. {q}" for i, q in enumerate(qs, 1))}])
            items = {x.no: x for x in out.choices[0].message.parsed.items}
            if set(items) == set(range(1, len(qs) + 1)):
                return [items[i] for i in range(1, len(qs) + 1)]
            print("번호가 맞지 않아 다시 요청", flush=True)
        except RateLimitError as e:
            limited += 1
            print("한도(429):", e.response.text[:900].replace("\n", " "), flush=True)
            if limited == 3:
                sys.exit("한도가 풀리지 않아 멈춤. 나중에 같은 명령으로 이어서 실행")
            time.sleep(45)
        except (InternalServerError, APIConnectionError) as e:
            print(f"일시 오류({type(e).__name__}), 다시 시도", flush=True)
            time.sleep(5 * (n + 1))
    sys.exit("재시도 끝에 실패. 나중에 같은 명령으로 이어서 실행")


print(f"[{model} {ver} {rnd}회차] {time.strftime('%H:%M:%S')} 시작", flush=True)
parts = []
for k, (tr, te) in enumerate(folds, 1):
    s = system_prompt(GUIDES[ver], tr)
    name = f"gemb{rnd}_{R.config_key(model, s, NOTE, SIZE)}"
    cache = R._load_cache(name)
    part = data.iloc[te]
    qs = list(part["question"])
    random.Random(42).shuffle(qs)  # 비슷한 문의가 몰리지 않게 섞되 순서는 고정
    for i in range(0, len(qs), SIZE):
        chunk = qs[i:i + SIZE]
        if all(q in cache for q in chunk):
            continue
        for q, x in zip(chunk, ask(s, chunk)):
            cache[q] = {"key": q, "route": x.route, "reason": x.reason}
            R._append_cache(name, cache[q])
        print(f"{time.strftime('%H:%M:%S')} 조각 {k}/5, {min(i + SIZE, len(qs))}/{len(qs)}건", flush=True)
    parts.append(part.assign(pred=[cache[q]["route"] for q in part["question"]]))
res = pd.concat(parts).sort_index()
miss = res[res.pred != res.route]
print(f"[완료] {model} {ver} {rnd}회차  오답 {len(miss)}  macro F1 {R.macro_f1(res):.3f}  "
      f"정답문의 오답 {(miss.source == 'inquiries').sum()}  어려운문의 오답 {(miss.source == 'hard').sum()}")
for r in miss.itertuples():
    print(f"    정답 {r.route:13s} 답 {r.pred:13s} {r.question}")
