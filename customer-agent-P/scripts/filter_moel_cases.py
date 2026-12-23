"""고용노동부 질의회시 CSV에서 담당자 참고용 사례만 고른다.

- 2018년 이후 회시만 쓴다(오래된 해석은 법 개정으로 맞지 않을 수 있음).
- 제목의 핵심어로 범주를 붙인다. 위에 있는 범주가 우선한다.
- 전화번호가 있는 행은 뺀다. 정답 데이터가 아니라 담당자 참고 자료다.
"""
import csv, io, re, sys

SRC, OUT = sys.argv[1], sys.argv[2]
SKIP = r"산업안전|안전보건|안전관리|복지기금|우리사주|노동조합|쟁의|교섭|단체협약|노사협의회|타임오프|근로시간\s*면제|퇴직연금사업자|파견|건설업"
RULES = [
    ("고충·징계", r"괴롭힘|성희롱|징계|감봉|정직"),
    ("퇴사·퇴직금", r"퇴직금|퇴직급여|중간정산|해고|사직|퇴사|갱신|계약\s*만료"),
    ("근태·휴가·휴직", r"연차|휴가|휴직|육아|출산|임신|근로시간|연장근로|선택적|탄력적|재택|휴게|휴일|주휴"),
    ("급여·복리후생", r"임금|수당|상여|성과급|퇴직연금|DC|DB|최저임금|식대|복리후생"),
    ("인사제도·증명서", r"취업규칙|근로계약|수습|채용|승진|전직|전보|정년|임금피크"),
]
rows = list(csv.DictReader(io.StringIO(open(SRC, "rb").read().decode("cp949"))))
out = []
for r in rows:
    year, title = r["회시일"][:4], r["질의제목"]
    if not year.isdigit() or int(year) < 2018 or re.search(SKIP, title):
        continue
    if not r["질의"].strip() or not r["회시"].strip():
        continue
    if re.search(r"01\d[- ]?\d{3,4}[- ]?\d{4}", " ".join(r.values())):
        continue
    cat = next((c for c, p in RULES if re.search(p, title)), None)
    if cat:
        out.append({"연번": r["연번"], "범주": cat, **{k: r[k] for k in ("회시일", "질의제목", "질의", "회시", "문서번호")}})
with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]))
    w.writeheader()
    w.writerows(out)
print(len(out))
