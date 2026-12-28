"""원문에서 두 사람의 업무 인연(추천·발탁·사제 등)을 새 관계 VOUCHED로 뽑는다.

비용을 줄이려고 두 사람 이름과 인연 표현이 함께 있는 문장만 골라 보낸다.
인용문이 원문에 그대로 있고 상대 이름이 인용문 안에 있을 때만 받아들인다.
"""
import json
import re
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel

import build_graph as B
import llm

URL = "https://raw.githubusercontent.com/88chacha/cinephile-agent-data/main/data/cinephile_d42_data.zip"
CUE = re.compile(r"추천|발탁|발견|스승|제자|선배|후배|친구|절친|인연|소개|연출부|조감독|조연출|제안|권유|캐스팅|동료|시나리오를|함께 작업|호흡")
KINDS = Literal["추천", "발탁", "사제·선후배", "제작진으로 함께함", "친분", "기타"]
SYSTEM = """영화인 두 사람 사이에 실제로 있었던 업무 인연을 뽑는다. 평판조회 때 '이 사람이 저 사람을 안다'는 근거로 쓴다.
- 문장에 분명히 적힌 관계만 뽑는다. 극중 배역끼리의 관계, 같은 작품에 출연했다는 사실만 있는 문장, 평론가의 평가는 뺀다.
- giver는 추천·발탁·가르침을 준 사람, receiver는 받은 사람이다. 방향이 없으면 순서는 상관없다.
- 사람은 실명 전체로 쓴다. 문장에서 주어가 빠졌으면 문서 주인공으로 채운다.
- quote는 문장의 일부를 글자 그대로 옮긴다. 해당하는 것이 없으면 빈 목록을 준다."""


# 결과를 직접 읽고 뺀 것
REJECT = {("임필성", "박해일"): "극중 배역의 선배", ("유아인", "김윤석"): "공동 출연 사실뿐", ("최민식", "송해성"): "공동 작업 사실뿐",
          ("최민식", "장백지"): "공동 출연 사실뿐"}


class Tie(BaseModel):
    id: int
    giver: str
    receiver: str
    kind: KINDS
    quote: str


class Ties(BaseModel):
    ties: list[Tie]


def docs():
    f = B.DATA / "cache/kb.zip"
    if not f.exists():
        f.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(URL, f)
    z = zipfile.ZipFile(f)
    return {n.split("/")[-1][:-3].replace("_", " "): z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".md")}


def candidates(people):
    out = []
    for name, text in docs().items():
        subject = re.sub(r"\s*\(.*?\)$", "", name)
        for line in text.split("\n"):
            if line.startswith("분류:") or re.search(r"\.\.\.|…| 역$", line):
                continue
            for s in re.split(r"(?<=[다요]\.)\s*", line):
                if not CUE.search(s) or len(s) > 600:
                    continue
                who = {p for p in people if p in s} | ({subject} & people)
                if len(who) >= 2:
                    out.append(dict(id=len(out), doc=name, subject=subject if subject in people else "", text=s.strip()))
    return out


def squash(s):
    return re.sub(r"\s+", "", s)


def accept(t, c, people):
    q = squash(t["quote"])
    if t["giver"] == t["receiver"] or not {t["giver"], t["receiver"]} <= people or len(q) < 8 or q not in squash(c["text"]):
        return False
    return all(n in c["text"] or n == c["subject"] for n in (t["giver"], t["receiver"])) and any(n in t["quote"] for n in (t["giver"], t["receiver"]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    g = B.load("graph/after.json")
    people = {n for e in g["edges"] for n, k in ((e["h"], e["h_type"]), (e["t"], e["t_type"])) if k == "Person" and re.fullmatch(r"[가-힣]{3,4}", n)}
    cs = candidates(people)
    print("후보 문장", len(cs), "글자", sum(len(c["text"]) for c in cs), "(전체 원문", sum(map(len, docs().values())), "글자)")
    if "--dry" in sys.argv:
        for c in cs[:60]:
            print(c["id"], c["doc"], "|", c["text"][:110])
        return
    size = 25
    batches = [cs[i:i + size] for i in range(0, len(cs), size)]
    ask = lambda b: llm.parse("ties", SYSTEM, "\n".join(f"[{c['id']}] (문서 주인공: {c['subject'] or '없음'}) {c['text']}" for c in b), Ties)["ties"]
    with ThreadPoolExecutor(4) as ex:
        found = [t for r in ex.map(ask, batches) for t in r]
    out, bad = [], []
    for t in found:
        # 모델이 문장 번호를 틀리게 적는 일이 있어 인용문으로 원문 문장을 찾는다
        c = next((c for c in cs if accept(t, c, people)), None)
        t = {k: t[k] for k in ("giver", "receiver", "kind", "quote")}
        ok = c and (t["giver"], t["receiver"]) not in REJECT
        (out if ok else bad).append({**t, "source": c and c["doc"]})
    (B.DATA / "ties.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for t in out:
        print("받음", t["giver"], "→", t["receiver"], t["kind"], "|", t["quote"][:90])
    for t in bad:
        print("버림", t["giver"], "→", t["receiver"], t["kind"], "|", t["quote"][:90])
    print(f"누적 비용 ${llm.spent():.4f}")


if __name__ == "__main__":
    main()
