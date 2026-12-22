"""실험 1: 교안 그대로의 세 라우터를 조정용(dev)으로 채점한다."""
import sys

import router as R
from prompts import CHOICES_V1, GUIDE_V1

d = R.load_data()
dev = {"정답문의 dev": d["gold_dev"], "어려운문의 dev": d["hard_dev"]}

classifiers = {
    "규칙": R.rule_classify,
    "LLM v1": R.make_llm_classifier(GUIDE_V1, tag="llm"),
    "Decisions v1": R.make_decision_classifier(GUIDE_V1, CHOICES_V1, tag="dec"),
}

show = sys.argv[1:] or []
for cname, clf in classifiers.items():
    for sname, data in dev.items():
        res = R.evaluate(clf, data, f"{cname} / {sname}")
        if cname in show:
            R.show_matrix(res)
            R.show_misses(res)
    print()
