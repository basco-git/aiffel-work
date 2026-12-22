"""실험 6: 비슷한 예시만 골라 넣기(임베딩 검색) — 교차검증.

문의마다 채점하지 않는 4조각에서 가장 비슷한 K건을 골라 예시로 넣는다(가장 비슷한 것이 맨 끝).
나머지 조건(gpt-6-luna, GUIDE_V2, 같은 5조각)은 최종 제출 설정과 같다.
사용법: python exp_knn.py [K, 기본 30]
"""
import sys
import time

import numpy as np
import pandas as pd

import router as R
from exp_cv import data, folds
from prompts import GUIDE_V2

K = int(sys.argv[1]) if len(sys.argv) > 1 else 30
MODEL = "gpt-6-luna"
EMB_MODEL = "text-embedding-3-small"
EMB_PATH = R.CACHE_DIR / "emb_labeled_small.npy"

# 1) 정답 있는 265건의 임베딩(한 번만 만들고 저장)
if EMB_PATH.exists():
    emb = np.load(EMB_PATH)
else:
    r = R.client.embeddings.create(model=EMB_MODEL, input=list(data["question"]))
    emb = np.array([d.embedding for d in r.data], dtype=np.float32)
    np.save(EMB_PATH, emb)
emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)

# 2) 문의마다 예시가 달라지므로 시스템 프롬프트를 문의별로 만든다
name = f"knn{K}_{R.config_key('knn', MODEL, EMB_MODEL, K, GUIDE_V2)}"
cache = R._load_cache(name)


def classify_with(question, examples):
    if question in cache:
        return cache[question]
    lines = "\n".join(f"- {q} → {r}" for q, r in examples)
    system = GUIDE_V2 + f"\n\n[예시: 이 문의와 비슷한 문의, 아래로 갈수록 더 비슷함]\n{lines}\n"
    resp = R.client.responses.parse(
        model=MODEL,
        input=[{"role": "system", "content": system}, {"role": "user", "content": f"고객 문의: {question}"}],
        text_format=R.RouteDecision,
    )
    d = resp.output_parsed
    out = ({"route": "OTHER", "confidence": 0.0, "reason": "모델이 답하지 않음"} if d is None
           else {"route": d.route, "confidence": d.confidence, "reason": d.reason})
    rec = {"key": question, **out}
    cache[question] = rec
    R._append_cache(name, rec)
    return rec


started = time.time()
parts = []
for tr, te in folds:
    jobs = []
    for i in te:
        sims = emb[tr] @ emb[i]
        top = np.array(tr)[np.argsort(sims)[-K:]]      # 덜 비슷한 것부터, 가장 비슷한 것이 맨 끝
        examples = [(data.at[j, "question"], data.at[j, "route"]) for j in top]
        jobs.append((data.at[i, "question"], examples))
    outs = R.predict(lambda job: classify_with(*job), jobs)
    part = data.iloc[te].copy()
    part["pred"] = [o["route"] for o in outs]
    part["confidence"] = [o["confidence"] for o in outs]
    parts.append(part)

res = pd.concat(parts).sort_index()
res.to_csv(R.CACHE_DIR / f"cvpred_knn{K}.csv", index=False, encoding="utf-8-sig")
g, h = res[res["source"] == "inquiries"], res[res["source"] == "hard"]
print(f"[비슷한 예시 {K}건] macro F1 {R.macro_f1(res):.3f}  오답 {(res.pred != res.route).sum()}  "
      f"정답문의 {R.macro_f1(g):.3f}  어려운문의 {R.macro_f1(h):.3f}  ({time.time() - started:.0f}초)")

# 3) 현재 설정(예시 전부)과 무엇이 달라졌는지
base = pd.read_csv(R.CACHE_DIR / "cvpred_gpt6_v2.csv")
print("\n[현재 설정과 결과가 갈린 문의]")
for b, (_, r) in zip(base.itertuples(), res.iterrows()):
    if b.pred != r["pred"]:
        mark = "개선" if r["pred"] == r["route"] else ("악화" if b.pred == b.route else "둘다오답")
        print(f"  {mark:4s} 정답 {r['route']:13s} 현재 {b.pred:13s} 비슷한예시 {r['pred']:13s} {r['question']}")
