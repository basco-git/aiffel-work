"""실험 5: 같은 설정(gpt-6-luna + GUIDE_V2)을 교차검증으로 여러 번 돌려 문의마다 다수결.

1회차는 exp_cv.py에서 저장한 결과(캐시 tag "cv")를 그대로 쓰고, 2회차부터는 캐시 tag를 바꿔 새로 부른다.
사용법: python exp_vote.py [회차 수, 기본 5]
"""
import sys
import time
from collections import Counter

import pandas as pd

import router as R
from exp_cv import data, folds
from prompts import GUIDE_V2

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
MODEL = "gpt-6-luna"


def run_once(i):
    tag = "cv" if i == 0 else f"cvrun{i}"
    parts = []
    for tr, te in folds:
        examples = [(q, r) for q, r in data.iloc[tr][["question", "route"]].values]
        clf = R.make_llm_classifier(GUIDE_V2, examples, model=MODEL, tag=tag)
        parts.append(R.evaluate(clf, data.iloc[te], "", verbose=False))
    return pd.concat(parts).sort_index()


runs = []
for i in range(N):
    t = time.time()
    res = run_once(i)
    runs.append(res)
    print(f"[{i + 1}회차] macro F1 {R.macro_f1(res):.3f}  오답 {(res.pred != res.route).sum()}  ({time.time() - t:.0f}초)", flush=True)

preds = pd.concat([r["pred"] for r in runs], axis=1)
vote = runs[0].copy()
vote["pred"] = [Counter(row).most_common(1)[0][0] for row in preds.values]
vote["agree"] = [Counter(row).most_common(1)[0][1] for row in preds.values]
print(f"\n[다수결 {N}회] macro F1 {R.macro_f1(vote):.3f}  오답 {(vote.pred != vote.route).sum()}")
print(f"회차별 오답: 최소 {min((r.pred != r.route).sum() for r in runs)}  최대 {max((r.pred != r.route).sum() for r in runs)}")
print(f"5회 모두 같은 답을 낸 문의: {(vote.agree == N).sum()} / {len(vote)}")
print("\n[답이 갈린 문의]")
for (_, r), row in zip(vote.iterrows(), preds.values):
    if r["agree"] < N:
        print(f"  정답 {r['route']:13s} 다수결 {r['pred']:13s} {dict(Counter(row))}  {r['question']}")
vote.to_csv(R.ROOT / "cache" / f"cvpred_gpt6_v2_vote{N}.csv", index=False, encoding="utf-8-sig")
