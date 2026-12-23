"""시드를 조정용과 holdout으로 나눈다. 문항 내용은 출력하지 않는다.

- 시드 단위로 나눠 같은 문의의 변형이 양쪽에 섞이지 않게 한다.
- 원본 카테고리 × 담당자 확인 필요 여부 비율을 맞춘다(조정용 60%, holdout 40%).
- 나누기 전에 대화·문서에서 내용이 노출된 시드는 조정용에 고정한다.
- 노무사에게 묻는 질문(ADV)은 이용 고객이 직원이 아니므로 제외한다.
"""
import csv, json, random, sys
from collections import defaultdict

SEEDS, OUT = sys.argv[1], sys.argv[2]
SEEN = {"PAY-01", "PAY-07", "LEAVE-05"}
seeds = [s for s in json.load(open(SEEDS, encoding="utf-8")) if not s["id"].startswith("ADV")]
groups = defaultdict(list)
for s in seeds:
    groups[(s["category"], s["requires_human"])].append(s["id"])
rng = random.Random(42)
split = {}
for key in sorted(groups):
    ids = sorted(groups[key])
    rng.shuffle(ids)
    ids.sort(key=lambda i: i in SEEN)  # 노출된 시드는 뒤로 보내 조정용에 남긴다
    n = round(len(ids) * 0.4)
    for k, i in enumerate(ids):
        split[i] = "holdout" if k < n else "조정용"
assert all(split[i] == "조정용" for i in SEEN)
with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["시드", "구분"])
    w.writerows((s["id"], split[s["id"]]) for s in seeds)
