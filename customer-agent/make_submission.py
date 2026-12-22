"""대회 제출 파일 만들기: competition/test.csv → submissions/<이름>.csv (id, route)

유형은 라우터만 고른다. 예시로는 정답이 있는 문의(193건 + 어려운 문의 72건) 전체를 쓴다.
사용법: python make_submission.py <설정이름>
"""
import sys
from pathlib import Path

import pandas as pd

import router as R
from prompts import GUIDE_V1, GUIDE_V2

d = R.load_data()
all_examples = [(q, r) for q, r in pd.concat([d["gold"], d["hard"]])[["question", "route"]].values]

CONFIGS = {
    "terra_v2_all": lambda: R.make_llm_classifier(GUIDE_V2, all_examples, model="gpt-5.6-terra", tag="sub"),
    "gpt6_v2_all": lambda: R.make_llm_classifier(GUIDE_V2, all_examples, model="gpt-6-luna", tag="sub"),
    "gpt6_v1_noex": lambda: R.make_llm_classifier(GUIDE_V1, model="gpt-6-luna", tag="sub"),
    "gpt6_v2_noex": lambda: R.make_llm_classifier(GUIDE_V2, model="gpt-6-luna", tag="sub"),
}

name = sys.argv[1]
clf = CONFIGS[name]()
test = pd.read_csv(R.ROOT / "competition" / "test.csv")
outs = R.predict(clf, list(test["question"]))
sub = pd.DataFrame({"id": test["id"], "route": [o["route"] for o in outs]})

assert len(sub) == 200 and sub["route"].isin(R.ROUTES).all() and sub["id"].is_unique
out_dir = R.ROOT / "submissions"
out_dir.mkdir(exist_ok=True)
path = out_dir / f"submission_{name}.csv"
sub.to_csv(path, index=False, encoding="utf-8")
print(f"저장: {path}")
print(sub["route"].value_counts().reindex(R.ROUTES).to_string())
conf = pd.Series([o["confidence"] for o in outs])
print(f"확신도 0.7 미만: {(conf < 0.7).sum()}건")
