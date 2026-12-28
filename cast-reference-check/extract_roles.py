"""배역 설명에서 역할 유형(북한 사람, 경찰·형사 등)을 뽑는다.

배역 이름과 위키백과 등장인물 설명을 함께 읽는다. 이미 분류한 배역은 다시 보내지 않는다(처음부터 하려면 --all). 모델이 근거로 든 단어가 그 설명에 그대로 있을 때만 받아들인다.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel

import build_graph as B
import collect_dramas as D
import llm
import wiki_parse as W

TYPES = ["북한 사람", "경찰·형사", "검사·변호사·판사", "의사·간호사", "군인", "왕·왕족·대신", "조직폭력배·범죄자", "기자·방송인", "교사·교수", "학생",
         "종교인·무당", "회사원·임원", "정치인·공무원", "정보요원·스파이", "예술인·연예인", "요리사·자영업자", "운전기사·노동자", "독립운동가", "귀신·괴물·초능력자"]
SYSTEM = """영화·드라마 배역 목록을 읽고 역할 유형을 고른다. 한 줄은 '코드 | 배역 이름과 설명'이다.
- 줄에 적힌 말만 근거로 삼는다. 작품이나 인물에 대해 알고 있는 지식은 쓰지 않는다. 이름만 있으면 건너뛴다.
- 그 배역 본인의 신분·직업일 때만 고른다. '형사의 아내', '북한 전문 기자'는 형사, 북한 사람이 아니다. 'CEO의 딸'은 회사원·임원이 아니다.
- 해당하는 유형을 모두 고른다(북한군 병사는 북한 사람과 군인).
- cue는 유형마다 근거가 된 짧은 말을 그 줄에서 글자 그대로 옮긴다(15자 이내).
- 해당 유형이 있는 줄만 답한다."""


# 결과를 모두 읽고 뺀 것: (배우, 역할 유형, 근거)
REJECT = {("탕웨이", "경찰·형사", "사건의 피의자"), ("박정민", "경찰·형사", "유력한 용의자"), ("권범택", "의사·간호사", "핵 물리학자"),
          ("박찬욱", "경찰·형사", "경찰청 사람들"), ("이무영", "경찰·형사", "경찰청 사람들")}      # 경찰청 사람들은 TV 프로그램 이름


class Hit(BaseModel):
    code: str
    type: Literal[tuple(TYPES)]
    cue: str


class Hits(BaseModel):
    hits: list[Hit]


def cast_lines(text):
    """등장인물 구역에서 {배우 이름: 배역 설명 전체}를 읽는다. 다음 줄의 ':' 설명도 잇는다."""
    out, cur = {}, None
    for title, body in W.sections(text):
        if not re.search(r"등장 ?인물|출연|캐스팅|배역", title):
            continue
        for line in body.split("\n"):
            m = re.match(r"\*+\s*'*(\[\[[^\]]+\]\]|[가-힣]{2,4})'*(.*)", line)
            if m:
                cur = W.clean(m[1])
                desc = re.sub(r"^[\s:：….\-–]+", "", W.clean(m[2]))
                if len(desc) > len(out.get(cur, "")):
                    out[cur] = desc
            elif cur and re.match(r"[:*]+\s*\S", line):
                out[cur] = (out[cur] + " " + W.clean(line.lstrip(":* "))) if cur in out else ""
            elif not line.strip() or line.startswith("="):
                cur = None
    return {k: v[:260] for k, v in out.items() if v}


def contexts():
    """출연 하나마다 배역 이름과 설명을 모은다."""
    g = B.load("graph/after.json")
    acted = [e for e in g["edges"] if e["r"] == "ACTED_IN"]
    more = B.load("added_films.json") if (B.DATA / "added_films.json").exists() else {}
    doc = {w: x.get("문서") for w, x in {**more, **B.load("casting.json")["films"]}.items()}
    pages = D.fetch(sorted({s for e in acted for s in e["sources"] if "KOBIS" not in s} | {doc[e["t"]] for e in acted if doc.get(e["t"])}))
    lines = {k: cast_lines(p["text"]) for k, p in pages.items()}
    dramas = {w["page"]: w for w in B.load("drama_works.json") if w["page"]}
    dpages = D.fetch(sorted({d["link"] for d in B.load("dramas.json") if d["link"]}))
    by_norm = {}
    for p in dpages.values():
        if p["title"] in dramas:
            by_norm.setdefault(B.norm(p["title"]), []).append(cast_lines(p["text"]))
    out = []
    for e in acted:
        name, work = B.re.sub(r"\s*\([^)]*\)$", "", e["h"]), e["t"]
        ch = e["props"].get("character") or ""
        if g["works"].get(work, {}).get("kind") == "드라마":
            found = [c[name] for c in by_norm.get(B.norm(work), []) if name in c]
        else:
            found = [c[name] for s, c in lines.items() if (B.norm(s) == B.norm(work) or s == doc.get(work)) and name in c]
        text = " / ".join(dict.fromkeys(x for x in [ch, *found] if x))
        if text:
            out.append(dict(code=f"R{len(out):04d}", actor=e["h"], work=work, character=ch or re.split(r" 역|[.:]", text)[0][:30], text=text))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cs = contexts()
    # 이름만 있는 배역(공백 없는 2~4자)은 유형을 알 수 없으므로 보내지 않는다
    send = [c for c in cs if not re.fullmatch(r"[가-힣]{2,4}( 역)?( / [가-힣]{2,4}( 역)?)*", c["text"])]
    old = [] if "--all" in sys.argv else B.load("roles.json")
    seen = {} if "--all" in sys.argv else {(x["actor"], x["work"]): x["text"] for x in B.load("role_texts.json")}
    send = [c for c in send if seen.get((c["actor"], c["work"])) != c["text"]]
    size = 90
    batches = [send[i:i + size] for i in range(0, len(send), size)]
    print("배역", len(cs), "보낼 줄", len(send), "글자", sum(len(c["text"]) for c in send), "묶음", len(batches), flush=True)
    if "--dry" in sys.argv:
        for c in send[::60]:
            print(c["code"], c["actor"], c["work"], "|", c["text"][:120])
        return
    if "--one" in sys.argv:
        batches = batches[:1]
    ask = lambda b: llm.parse("roles", SYSTEM, "\n".join(f"{c['code']} | {c['text']}" for c in b), Hits, effort="low")["hits"]
    with ThreadPoolExecutor(5) as ex:
        found = [h for r in ex.map(ask, batches) for h in r]
    by = {c["code"]: c for c in cs}
    squash = lambda s: re.sub(r"\s", "", s)
    now = {(c["actor"], c["work"]) for c in cs}
    out, bad = {("전", i): x for i, x in enumerate(old) if (x["actor"], x["work"]) in now}, []
    had = {(x["actor"], x["work"], x["type"]) for x in out.values()}
    for h in found:
        c = by.get(h["code"])
        if c and ((c["actor"], h["type"], h["cue"]) in REJECT or (c["actor"], c["work"], h["type"]) in had):
            continue
        if c and h["cue"].strip() and squash(h["cue"]) in squash(c["text"]):
            out.setdefault((h["code"], h["type"]), dict(actor=c["actor"], work=c["work"], character=c["character"], type=h["type"], cue=h["cue"], text=c["text"]))
        else:
            bad.append(h)
    if "--one" not in sys.argv:
        (B.DATA / "roles.json").write_text(json.dumps(list(out.values()), ensure_ascii=False, indent=1), encoding="utf-8")
        (B.DATA / "role_texts.json").write_text(json.dumps([{k: c[k] for k in ("actor", "work", "character", "text")} for c in cs], ensure_ascii=False, indent=0), encoding="utf-8")
    import collections
    print("받음", len(out), "버림", len(bad), bad[:5])
    print(collections.Counter(r["type"] for r in out.values()))
    for r in list(out.values())[:: max(1, len(out) // 40)]:
        print(r["type"], "|", r["actor"], r["work"], "|", r["cue"], "|", r["text"][:80])
    print(f"누적 비용 ${llm.spent():.4f}")


if __name__ == "__main__":
    main()
