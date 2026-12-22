"""실험 4: 교차검증으로 후보 비교 (gpt-6-luna 구조화 출력, Decisions API + v2 기준·예시).
exp_cv.py와 같은 5조각(random_state=42)을 쓴다."""
import sys, time
import pandas as pd
import router as R
from prompts import GUIDE_V2, CHOICES_V1
from exp_cv import data, folds, run_cv

def run_dec_cv(name):
    started = time.time(); parts = []
    for k, (tr, te) in enumerate(folds):
        ex = "\n".join(f"- {q} → {r}" for q, r in data.iloc[tr][["question", "route"]].values)
        clf = R.make_decision_classifier(GUIDE_V2 + "\n[예시]\n" + ex, CHOICES_V1, tag="cvdec")
        parts.append(R.evaluate(clf, data.iloc[te], f"{name} 조각{k+1}", verbose=False))
    res = pd.concat(parts).sort_index()
    res.to_csv(R.ROOT / "cache" / f"cvpred_{name}.csv", index=False, encoding="utf-8-sig")
    print(f"[완료] {name} macro F1 {R.macro_f1(res):.3f} 오답 {(res.pred != res.route).sum()} ({time.time()-started:.0f}초)", flush=True)

which = sys.argv[1:] or ["gpt6_v2", "dec_v2"]
if "gpt6_v2" in which:
    row, _ = run_cv("gpt6_v2", GUIDE_V2, "gpt-6-luna"); 
if "dec_v2" in which:
    run_dec_cv("dec_v2")
