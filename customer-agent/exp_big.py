"""실험 9: 상위 모델 교차검증(v2, v5). 제출하지 않는다.

사용법: python exp_big.py <모델> <회차> [--estimate]
판단 기준(실행 전에 정함): 1회 오답이 8건 이하인 설정만 2·3회차를 더 돌리고, 3회 평균 8건 이하이면 채택 후보.
비용이 MAX_USD를 넘으면 새 호출을 멈춘다. 끝난 호출은 캐시에 남아 다시 과금되지 않는다.
"""
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import router as R
from exp_cv import data, folds
from exp_v5 import GUIDE_V5
from prompts import GUIDE_V2

# 100만 토큰당 달러: 입력, 캐시 입력, 캐시 쓰기, 출력 (developers.openai.com/api/docs/pricing, 2026-12-22)
PRICE = {"gpt-6.2-sol": (2, 0.1, 2.5, 10), "gpt-6.3-astra": (8, 0.4, 10, 40)}
MAX_USD = {"gpt-6.2-sol": 5, "gpt-6.3-astra": 15}
GUIDES = {"v2": GUIDE_V2, "v5": GUIDE_V5}
lock = threading.Lock()
spent = 0.0


def system_prompt(guide, tr):
    ex = data.iloc[tr][["question", "route"]].values
    return guide + "\n\n[예시]\n" + "\n".join(f"- {q} → {r}" for q, r in ex) + "\n"


def ask(model, system, name, cache, q):
    global spent
    if q in cache:
        return
    if spent > MAX_USD[model]:
        raise SystemExit("비용 상한에 닿아 멈춤")
    r = R.client.responses.parse(model=model, text_format=R.RouteDecision,
                                 input=[{"role": "system", "content": system},
                                        {"role": "user", "content": f"고객 문의: {q}"}])
    u, (pi, pc, pw, po) = r.usage, PRICE[model]
    hit = u.input_tokens_details.cached_tokens
    # 캐시되지 않은 입력은 더 비싼 '캐시 쓰기' 단가로 계산해 비용을 낮게 잡지 않는다
    usd = (hit * pc + (u.input_tokens - hit) * max(pi, pw) + u.output_tokens * po) / 1e6
    d = r.output_parsed
    with lock:
        spent += usd
        cache[q] = {"key": q, "route": d.route, "confidence": d.confidence, "reason": d.reason}
    R._append_cache(name, cache[q])


def run(model, ver, rnd):
    t, jobs, caches = time.time(), [], []
    for tr, te in folds:
        s = system_prompt(GUIDES[ver], tr)
        name = f"big{rnd}_{R.config_key(model, s)}"
        c = R._load_cache(name)
        caches.append((te, c))
        jobs.append((s, name, c, list(data.iloc[te]["question"])))
    # 조각마다 첫 1건을 먼저 불러 프롬프트 캐시를 만든 뒤 나머지를 동시에 부른다
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda j: ask(model, j[0], j[1], j[2], j[3][0]), jobs))
        list(pool.map(lambda a: ask(model, *a), [(s, n, c, q) for s, n, c, qs in jobs for q in qs[1:]]))
    res = pd.concat([data.iloc[te].assign(pred=[c[q]["route"] for q in data.iloc[te]["question"]]) for te, c in caches]).sort_index()
    miss = res[res.pred != res.route]
    print(f"[{model} {ver} {rnd}회차] 오답 {len(miss)}  macro F1 {R.macro_f1(res):.3f}  "
          f"누적 ${spent:.2f}  ({time.time() - t:.0f}초)", flush=True)
    for r in miss.itertuples():
        print(f"    정답 {r.route:13s} 답 {r.pred:13s} {r.question}")


if __name__ == "__main__":
    model, rnd = sys.argv[1], sys.argv[2]
    if "--estimate" in sys.argv:
        chars = {v: len(system_prompt(g, folds[0][0])) for v, g in GUIDES.items()}
        pi, pc, pw, po = PRICE[model]
        n = len(data)
        for label, tok, out, hit in [("낮게", 0.6, 100, 0.9), ("높게", 1.0, 600, 0.0)]:
            usd = sum(n * (c * tok * (hit * pc + (1 - hit) * pw) + out * po) / 1e6 for c in chars.values())
            print(f"{model} v2+v5 1회 {label} 잡으면 ${usd:.2f}  (글자 수 {chars})")
    else:
        for v in GUIDES:
            run(model, v, rnd)
