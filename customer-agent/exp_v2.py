"""실험 2: 프롬프트 v2, 예시 넣기, 분류 모델 비교. 조정용(dev)으로만 채점한다.

예시는 채점하는 묶음과 겹치지 않게 holdout 쪽 문의에서만 가져온다(교차 방식).
"""
import sys

import pandas as pd

import router as R
from prompts import GUIDE_V1, GUIDE_V2

d = R.load_data()
dev = pd.concat([d["gold_dev"], d["hard_dev"]], ignore_index=True)
hold_examples = [(q, r) for q, r in pd.concat([d["gold_hold"], d["hard_hold"]])[["question", "route"]].values]

configs = {
    "LLM v1": R.make_llm_classifier(GUIDE_V1, tag="llm"),
    "LLM v2": R.make_llm_classifier(GUIDE_V2, tag="llm"),
    "LLM v2+예시": R.make_llm_classifier(GUIDE_V2, hold_examples, tag="llm"),
    "terra v2": R.make_llm_classifier(GUIDE_V2, model="gpt-5.6-terra", tag="llm"),
    "terra v2+예시": R.make_llm_classifier(GUIDE_V2, hold_examples, model="gpt-5.6-terra", tag="llm"),
}

show = sys.argv[1:]
rows = []
for name, clf in configs.items():
    res = R.evaluate(clf, dev, f"{name} / dev 132건")
    g = res[res["source"] == "inquiries"]
    h = res[res["source"] == "hard"]
    rows.append({"설정": name, "dev 전체": R.macro_f1(res), "정답문의": R.macro_f1(g), "어려운문의": R.macro_f1(h),
                 "정확도": (res["pred"] == res["route"]).mean()})
    if name in show:
        R.show_matrix(res)
        R.show_misses(res)
print()
print(pd.DataFrame(rows).round(3).to_string(index=False))
