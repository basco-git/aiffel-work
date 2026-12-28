"""확인 문항을 세 그래프에 넣어 답을 나란히 남긴다. LLM을 부르지 않으므로 비용이 없다."""
import csv
import sys

import agent
import llm

sys.stdout.reconfigure(encoding="utf-8")
rows = [r for f in ("checks", "checks_new", "checks_role", "checks_casting") for r in csv.DictReader(open(agent.ROOT / f"data/{f}.csv", encoding="utf-8-sig"))]
for r in rows:
    print(f"\n[{r['번호']}] {r['질문']}\n   기대: {r['기대 결과']}")
    for g in ("before", "schema", "after"):
        r[g] = agent.ask(r["질문"], g)["answer"]
        print(f"   {g:7}: {r[g]}")
# 답을 직접 읽고 매긴 판정. 답이 바뀌면 다시 읽어야 한다
O, H, X = "맞음", "일부 맞음", "틀림"
JUDGE = {"1": (X, O, O, "그래프: 괴물이 두 작품으로 갈라져 3편으로 셈"), "2": (X, X, O, "그래프: 드라마가 없음"), "3": (X, X, O, "그래프: 드라마가 없음"),
         "4": (X, O, O, "그래프: 이름이 같은 《선물》 두 작품이 합쳐짐"), "5": (X, O, O, "그래프: 이병헌 배우와 감독이 합쳐짐"),
         "6": (O, O, O, ""), "7": (O, O, O, ""), "8": (O, O, O, ""), "N1": (O, O, O, ""), "N2": (O, O, O, "전에는 기주봉을 거치는 같은 길이의 길을 답함"), "N3": (O, O, O, "전에는 《밀정》의 감독이 이어지지 않아 5편으로 셈"),
         "N4": (X, X, O, "그래프: 추천 기록과 드라마가 없어 송강호로 답함"), "N5": (X, X, O, "그래프: 발탁 관계가 없음"),
         "N6": (X, X, O, "그래프: 원문에 변희봉의 수상만 있고 《괴물》 출연 삼중항이 없음. KOBIS 출연진으로 채움"),
         "N7": (O, O, O, ""), "N8": (O, O, O, ""), "N9": (O, O, O, ""), "N10": (H, O, O, "그래프: 배우 이병헌의 《광해》가 섞임"), "N11": (O, O, O, ""), "N12": (O, O, O, ""),
         "R1": (X, X, O, "그래프: 배역 속성에 역할 유형이 없어 '북한 전문 기자'를 고르고 송강호·신하균·현빈을 놓침"),
         "R2": (X, X, O, "그래프: 배역 이름 '오경필'만 있고 북한군이라는 설명이 없음"), "R3": (H, O, O, "그래프: 일본판 더빙 성우와 화면해설 성우가 출연자로 섞임"),
         "R4": (X, X, H, "그래프: 전에는 드라마와 역할이 없음. 바꾼 뒤에는 유형이 '의사·간호사'라 간호사 역이 섞임"),
         "R5": (O, O, O, ""), "R6": (O, O, O, ""),
         "C1": (X, X, O, "그래프: 성별·나이와 역할 유형이 없음"), "C2": (X, X, O, "그래프: 관객 수와 역할 유형이 없음"),
         "C3": (X, X, O, "그래프: 배역 설명과 역할 유형이 없어 경찰 역을 찾지 못함"), "C4": (O, O, O, "전에는 자료가 없어서, 후에는 조회한 결과로 없다고 답함")}
for r in rows:
    r["판정_전"], r["판정_스키마만"], r["판정_후"], r["틀린 원인"] = JUDGE[r["번호"]]
for k in ("판정_전", "판정_스키마만", "판정_후"):
    print(k, {v: sum(r[k] == v for r in rows) for v in (O, H, X)})
with open(agent.ROOT / "output/checks_result.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys(), restval="")
    w.writeheader()
    w.writerows(rows)
print(f"\n누적 비용 ${llm.spent():.4f}")
