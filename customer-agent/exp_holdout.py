"""holdout 확인: 조정용(dev)으로 정한 설정을 처음 보는 holdout으로 채점한다.

예시는 dev 쪽 문의에서만 가져온다. 이 결과를 보고 프롬프트를 고치면 holdout은 더 이상 처음 보는 문의가 아니다.
"""
import sys

import pandas as pd

import router as R
from prompts import GUIDE_V1, GUIDE_V2, CHOICES_V1

d = R.load_data()
hold = pd.concat([d["gold_hold"], d["hard_hold"]], ignore_index=True)
dev_examples = [(q, r) for q, r in pd.concat([d["gold_dev"], d["hard_dev"]])[["question", "route"]].values]

configs = {
    "규칙": R.rule_classify,
    "LLM v1": R.make_llm_classifier(GUIDE_V1, tag="llm"),
    "Decisions v1": R.make_decision_classifier(GUIDE_V1, CHOICES_V1, tag="dec"),
    "LLM v2+예시": R.make_llm_classifier(GUIDE_V2, dev_examples, tag="llm"),
    "terra v2+예시": R.make_llm_classifier(GUIDE_V2, dev_examples, model="gpt-5.6-terra", tag="llm"),
}

show = sys.argv[1:]
rows = []
for name, clf in configs.items():
    res = R.evaluate(clf, hold, f"{name} / holdout {len(hold)}건")
    g = res[res["source"] == "inquiries"]
    h = res[res["source"] == "hard"]
    rows.append({"설정": name, "holdout 전체": R.macro_f1(res), "정답문의": R.macro_f1(g), "어려운문의": R.macro_f1(h)})
    if name in show:
        R.show_matrix(res)
        R.show_misses(res)
print()
print(pd.DataFrame(rows).round(3).to_string(index=False))
