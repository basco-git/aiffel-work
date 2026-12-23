"""1350 자주 묻는 질문에서 직원 HR 문의와 관련된 분류만 골라 나눈다. 문항 내용은 출력하지 않는다.

- 실업급여·수급자격은 고용센터 업무가 많아 10건만 뽑는다.
- 나누기 전에 표본으로 제목이 노출된 문항은 조정용에 고정한다.
"""
import csv, io, random, sys
from collections import Counter, defaultdict

SRC, OUT = sys.argv[1], sys.argv[2]
USE = {"임금퇴직금", "육아휴직급여", "출산전후휴가급여", "육아기근로시간단축급여", "부당해고", "근로시간", "출산육아휴직", "근로계약"}
UNEMP = {"실업급여", "수급자격"}
SEEN = {
    "임금명세서 작성시 어떤 항목을 기재해야 하나요", "육아기 근로시간 단축급여 신청은 어떻게 하나요?",
    "육아휴직급여를 받을 수 있는 요건은 어떻게 되나요?", "꼭 방문해서 신청해야 하나요",
    "휴업수당을 적게 주는데 실업급여 가능한가요?", "자진퇴사의 경우 실업급여 자격", "예술인의 실업급여 수급요건",
}
rows = list(csv.DictReader(io.StringIO(open(SRC, "rb").read().decode("cp949"))))
for i, r in enumerate(rows, 1):
    r["시드"] = f"FAQ-{i:03d}"
rng = random.Random(42)
pick = [r for r in rows if r["분류명"] in USE]
pick += rng.sample([r for r in rows if r["분류명"] in UNEMP and r["제목"].strip() not in SEEN], 10)
groups, seen_title = defaultdict(list), set()
for r in pick:
    if r["제목"].strip() not in seen_title and r["답변내용"].strip():
        seen_title.add(r["제목"].strip())
        groups["실업급여" if r["분류명"] in UNEMP else r["분류명"]].append(r)
out = []
for key in sorted(groups):
    g = groups[key]
    rng.shuffle(g)
    g.sort(key=lambda r: r["제목"].strip() in SEEN)
    n = min(round(len(g) * 0.5), sum(r["제목"].strip() not in SEEN for r in g))
    for k, r in enumerate(g):
        out.append({"시드": r["시드"], "구분": "holdout" if k < n else "조정용", "분류명": r["분류명"], "문의": r["내용"].strip(), "제목": r["제목"], "답변": r["답변내용"], "등록일": r["등록일"]})
out.sort(key=lambda r: r["시드"])
with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]))
    w.writeheader()
    w.writerows(out)
print(len(out), Counter((r["분류명"], r["구분"]) for r in out))
