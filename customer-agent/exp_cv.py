"""실험 3: 정답 있는 265건(문의 193 + 어려운 문의 72)으로 5조각 교차검증.

한 조각을 채점할 때 나머지 4조각만 예시로 넣는다. 채점하는 문의는 예시에 들어가지 않는다.
사용법: python exp_cv.py [설정이름 ...]   (이름을 주면 그 설정만 돌린다)
"""
import sys
import time

import pandas as pd
from sklearn.model_selection import StratifiedKFold

import router as R
from prompts import GUIDE_V1, GUIDE_V2, GUIDE_V3, GUIDE_V4, GUIDE_V4B

d = R.load_data()
data = pd.concat([d["gold"], d["hard"]], ignore_index=True)
data["hard_type"] = data["hard_type"].fillna("")
skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
folds = list(skf.split(data, data["route"]))

TERRA = "gpt-5.6-terra"
LUNA = "gpt-5.6-luna"
CONFIGS = {
    "terra_v1": (GUIDE_V1, TERRA),
    "terra_v2": (GUIDE_V2, TERRA),
    "terra_v3": (GUIDE_V3, TERRA),
    "luna_v3": (GUIDE_V3, LUNA),
    "gpt6_v4": (GUIDE_V4, "gpt-6-luna"),
    "gpt6_v4b": (GUIDE_V4B, "gpt-6-luna"),
}


def run_cv(name, guide, model):
    started = time.time()
    parts = []
    for k, (tr, te) in enumerate(folds):
        examples = [(q, r) for q, r in data.iloc[tr][["question", "route"]].values]
        clf = R.make_llm_classifier(guide, examples, model=model, tag="cv")
        parts.append(R.evaluate(clf, data.iloc[te], f"{name} 조각{k + 1}", verbose=False))
    res = pd.concat(parts).sort_index()
    res.to_csv(R.ROOT / "cache" / f"cvpred_{name}.csv", index=False, encoding="utf-8-sig")
    fold_f1 = [R.macro_f1(p) for p in parts]
    g = res[res["source"] == "inquiries"]
    h = res[res["source"] == "hard"]
    row = {"설정": name, "macro F1": R.macro_f1(res), "조각별 최저": min(fold_f1), "조각별 최고": max(fold_f1),
           "정답문의": R.macro_f1(g), "어려운문의": R.macro_f1(h), "오답": int((res["pred"] != res["route"]).sum()),
           "초": round(time.time() - started)}
    print(f"[완료] {row}", flush=True)
    return row, res


if __name__ == "__main__":
    names = sys.argv[1:] or list(CONFIGS)
    rows = []
    for n in names:
        row, _ = run_cv(n, *CONFIGS[n])
        rows.append(row)
    print()
    print(pd.DataFrame(rows).round(3).to_string(index=False))
