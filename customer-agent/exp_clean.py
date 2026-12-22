"""실험 7: 정답 오류 정리 — 다중의도 문의 중 '먼저 말한 용건' 규칙(12건 중 11건)에서 벗어난 예외 1건을 예시에서 뺀다.

1) 교차검증: 예시에서만 빼고, 채점은 원래 정답 그대로(다른 문의에 부작용이 있는지 본다)
2) test 200건: 정리한 예시 264건으로 분류해 현재 제출과 비교한다. 제출하지 않는다.
"""
import time

import pandas as pd

import router as R
from exp_cv import data, folds
from prompts import GUIDE_V2

MODEL = "gpt-6-luna"
EXCLUDE = {"색상 재고랑 오늘 출고 여부 같이 알려주세요."}
assert data["question"].isin(EXCLUDE).sum() == 1

# 1) 교차검증
started = time.time()
parts = []
for tr, te in folds:
    ex = [(q, r) for q, r in data.iloc[tr][["question", "route"]].values if q not in EXCLUDE]
    clf = R.make_llm_classifier(GUIDE_V2, ex, model=MODEL, tag="cvclean")
    parts.append(R.evaluate(clf, data.iloc[te], "", verbose=False))
res = pd.concat(parts).sort_index()
base = pd.read_csv(R.CACHE_DIR / "cvpred_gpt6_v2.csv")
print(f"[교차검증] 정리 전 오답 {(base.pred != base.route).sum()}  정리 후 오답 {(res.pred != res.route).sum()}  "
      f"macro F1 {R.macro_f1(res):.3f}  ({time.time() - started:.0f}초)")
for b, (_, r) in zip(base.itertuples(), res.iterrows()):
    if b.pred != r["pred"]:
        print(f"  갈림  정답 {r['route']:13s} 정리 전 {b.pred:13s} 정리 후 {r['pred']:13s} {r['question']}")

# 2) test 200건
all_ex = [(q, r) for q, r in data[["question", "route"]].values if q not in EXCLUDE]
clf = R.make_llm_classifier(GUIDE_V2, all_ex, model=MODEL, tag="sub")
test = pd.read_csv(R.ROOT / "competition" / "test.csv")
outs = R.predict(clf, list(test["question"]))
sub = pd.DataFrame({"id": test["id"], "route": [o["route"] for o in outs]})
assert len(sub) == 200 and sub["route"].isin(R.ROUTES).all()
sub.to_csv(R.ROOT / "submissions" / "submission_gpt6_v2_clean.csv", index=False, encoding="utf-8")
cur = pd.read_csv(R.ROOT / "submissions" / "submission_gpt6_v2_all.csv")
diff = sub["route"] != cur["route"]
print(f"\n[test] 현재 제출과 다른 문의 {diff.sum()}건 (제출하지 않음)")
for i in diff[diff].index:
    print(f"  {test.at[i, 'id']}  현재 {cur.at[i, 'route']:13s} → 정리 후 {sub.at[i, 'route']:13s} {test.at[i, 'question']}")
