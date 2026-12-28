"""캐스팅에 쓸 정보를 모은다: 배우의 출생 연도·성별, 영화의 관객 수.

- 출생·성별: 위키백과 분류를 먼저 쓰고, 없으면 같은 문서에 이어진 위키데이터를 쓴다. 출생 연도가 1년 다르면 위키백과를 따르고 출처에 적으며, 그보다 다르면 넣지 않는다.
- 관객 수: '대한민국의 영화 흥행 기록' 표와 영화 문서에서 읽는다. 감독이나 출연진 이름이 문서에 있어야 같은 영화로 본다.
이름만 보고 짐작하지 않는다. 확인하지 못하면 비워 둔다.
"""
import collections
import json
import re
import sys

import build_graph as B
import collect_dramas as D
import wiki_parse as W

WIKIDATA = "https://www.wikidata.org/w/api.php?"
SEX = {"Q6581097": "남성", "Q6581072": "여성"}


def wiki_pages(titles, prop, **more):
    for i in range(0, len(titles), 50):
        q, cont = dict(action="query", titles="|".join(titles[i:i + 50]), prop=prop, format="json", formatversion=2, redirects=1, **more), {}
        while True:
            r = D.call({**q, **cont})
            yield from r["query"]["pages"]
            if "continue" not in r:
                break
            cont = r["continue"]


def wikidata(ids):
    out, ko = {}, D.API
    D.API = WIKIDATA
    try:
        for i in range(0, len(ids), 50):
            r = D.call(dict(action="wbgetentities", ids="|".join(ids[i:i + 50]), props="claims", format="json"))
            for k, e in r["entities"].items():
                val = lambda p: [c["mainsnak"]["datavalue"]["value"] for c in e.get("claims", {}).get(p, []) if "datavalue" in c["mainsnak"]]
                births = {int(v["time"][1:5]) for v in val("P569") if v["precision"] >= 9}
                sexes = {SEX.get(v["id"], "") for v in val("P21")}
                human = any(v["id"] == "Q5" for v in val("P31"))
                out[k] = dict(birth=births.pop() if len(births) == 1 else None, sex=sexes.pop() if len(sexes) == 1 else "", human=human)
    finally:
        D.API = ko
    return out


def collect_people(g, people):
    actors = sorted({e["h"] for e in g["edges"] if e["r"] in ("ACTED_IN", "DIRECTED")})
    page = {n: (n if "(" in n and "드라마 연출" not in n else people.main(n)) for n in actors}
    titles = sorted({p for p in page.values() if p})
    cats, item = collections.defaultdict(set), {}
    for p in wiki_pages(titles, "categories", cllimit="max"):
        cats[p["title"]] |= {c["title"] for c in p.get("categories", [])}
    for p in wiki_pages(titles, "pageprops", ppprop="wikibase_item"):
        if "pageprops" in p:
            item[p["title"]] = p["pageprops"]["wikibase_item"]
    data = wikidata(sorted(set(item.values())))
    out, conflict = {}, []
    for n, p in page.items():
        c, d = " ".join(cats.get(p, ())), data.get(item.get(p), {})
        if d and not d["human"]:
            out[n] = dict(문서=p, 사람아님=True)         # 배역 이름이 배우로 잘못 뽑힌 것
            continue
        b = re.search(r"(\d{4})년 출생", c)
        b = int(b[1]) if b else None
        s = {x for w, x in (("여자|여배우", "여성"), ("남자|남배우", "남성")) if re.search(w, c)}
        s = s.pop() if len(s) == 1 else ""
        if b and d.get("birth") and b != d["birth"] or s and d.get("sex") and s != d["sex"]:
            conflict.append((n, p, b, d.get("birth"), s, d.get("sex")))
        gap = abs(b - d["birth"]) if b and d.get("birth") else 0
        birth = None if gap > 1 else b or d.get("birth")      # 1년 차이는 위키백과를 따르고 출처에 남긴다
        sex = "" if s and d.get("sex") and s != d["sex"] else s or d.get("sex", "")
        if birth or sex:
            src = lambda own, x: "위키백과 분류" if own else "위키데이터" if x else ""
            out[n] = dict(문서=p, 출생=birth, 성별=sex, 출생_출처=src(b, birth) + (f"(위키데이터는 {d['birth']}년)" if gap == 1 else ""), 성별_출처=src(s, sex))
    print("인물", len(actors), "출생", sum(bool(x.get("출생")) for x in out.values()), "성별", sum(bool(x.get("성별")) for x in out.values()),
          "사람 아님", [n for n, x in out.items() if x.get("사람아님")], "\n서로 다름", conflict)
    return out


def number(s):
    """'13,019,740명', '300만', '1,398만 4천'을 수로 바꾼다."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(만)?\s*(\d[\d,]*)?", s)
    if not m:
        return None
    n = float(m[1].replace(",", ""))
    return int(n * 10000 + (int(m[3].replace(",", "")) if m[3] else 0)) if m[2] else int(n)


def collect_films(g):
    films = sorted(w for w, d in g["works"].items() if d["kind"] == "영화")
    who = collections.defaultdict(set)
    for e in g["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            who[e["t"]].add((e["r"], B.re.sub(r"\s*\(.*", "", e["h"])))
    cand = {w: list(dict.fromkeys([w, re.sub(r"\s*\(.*", "", w) + " (영화)", *([f"{re.sub(r'\s*\(.*', '', w)} ({g['works'][w]['year']}년 영화)"] if g["works"][w].get("year") else []), re.sub(r"\s*\(.*", "", w)])) for w in films}
    for w in films:                                       # KOBIS 제목의 띄어쓰기와 대소문자로도 찾는다
        if (t := g["works"][w].get("제목")) and t != re.sub(r"\s*\(.*", "", w):
            cand[w] += [t, f"{t} (영화)", f"{t} ({g['works'][w]['year']}년 영화)"]
    plain = lambda x: B.norm(re.sub(r"\s*\(.*", "", x))
    same = lambda w, title: plain(title).startswith(plain(w))     # 다른 작품으로 넘겨주는 문서는 쓰지 않는다
    pages = D.fetch(sorted({t for ts in cand.values() for t in ts}))
    rank = D.fetch(["대한민국의 영화 흥행 기록"])["대한민국의 영화 흥행 기록"]["text"]
    table = {}
    for block in re.findall(r"\{\|.*?\n\|\}", rank, re.S):
        for r in W.parse_table(block):
            r = {W.clean(k): W.clean(v) for k, v in r.items()}
            title = next((v for k, v in r.items() if re.search("제목|영화", k)), "")
            count = next((v for k, v in r.items() if "관객" in k), "")
            # '1990년대' 칸이 앞에 있는 표에서는 날짜가 온전히 적힌 칸의 연도를 쓴다
            y = next((d for v in r.values() if (d := re.match(r"(?:19|20)\d\d(?=[-.년]\s?\d)", v))), None) or re.search(r"(19|20)\d\d", next((v for k, v in r.items() if re.search("개봉|연도|년", k)), ""))
            if title and count and (n := number(count)) and n > 100000:
                table.setdefault(B.norm(title), (n, int(y[0]) if y else None))
    extra = {w: f"{re.sub(r'\s*\(.*', '', w)} ({table[k][1]}년 영화)" for w in films if (k := B.norm(re.sub(r"\s*\(.*", "", w))) in table and not any(t in pages for t in cand[w] if "영화 정보" in pages.get(t, {}).get("text", ""))}
    pages.update(D.fetch(sorted(set(extra.values()))))
    for w, t in extra.items():
        cand[w].append(t)
    out = {}
    for w in films:
        page = next((pages[t] for t in cand[w] if t in pages and "영화 정보" in pages[t]["text"] and same(w, pages[t]["title"])
                     and any(n in pages[t]["text"] for r, n in who[w] if r == "DIRECTED") | (sum(n in pages[t]["text"] for r, n in who[w]) >= min(2, len(who[w])))), None)
        text = page["text"] if page else ""
        y = re.search(r"\|\s*개봉일?\s*=.*?((?:19|20)\d\d)", text)
        rec = dict(문서=page["title"], 개봉=int(y[1]) if y else None) if page else {}
        m = re.search(r"\|\s*관객 ?수?\s*=[ \t]*([^\n|]*(?:\{\{[^}]*\}\}[^\n|]*)*)", text)
        box = re.sub(r"<ref.*?(</ref>|/>)|<ref.*", "", m[1]) if m else ""
        parts = [p for p in re.split(r"<br\s*/?>", box) if re.search(r"\d", p)]
        best = next((p for p in parts if "대한민국" in p and "서울" not in p), next((p for p in parts if "서울" not in p), ""))
        n = number(best) if best else None
        body = re.search(r"누적 ?(?:관객 ?수?)[는은이가 ]*(?:총 )?(\d[\d,]*(?:만)?(?: ?\d[\d,]*)?)\s*(?:여 ?)?명", text)
        t = table.get(B.norm(re.sub(r"\s*\(.*", "", w)))
        if page and t and (not t[1] or not rec["개봉"] or abs(t[1] - rec["개봉"]) <= 1):
            rec.update(관객=t[0], 관객_출처="위키백과 '대한민국의 영화 흥행 기록'")
        elif n and n >= 1000:
            rec.update(관객=n, 관객_출처=f"위키백과 '{page['title']}' 정보 상자")
        elif body and number(body[1]) % 100000:          # '200만 돌파'처럼 딱 떨어지는 수는 상영 도중 기록이라 쓰지 않는다
            rec.update(관객=number(body[1]), 관객_출처=f"위키백과 '{page['title']}' 본문")
        if rec:
            out[w] = rec
    left = {k: v for k, v in table.items() if v[0] not in {x.get("관객") for x in out.values()}}
    print("순위 표에서 이어지지 않은 영화", left)
    print("영화", len(films), "문서 확인", len(out), "관객 수", sum("관객" in x for x in out.values()), "순위 표", len(table))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    # 이 자료를 넣기 전의 그래프를 읽는다. 넣은 뒤의 그래프를 읽으면 뺀 사람이 명단에서 사라져 결과가 돌 때마다 달라진다
    g = B.after_graph(B.load("raw/triples.json"), B.load("name_rules.json"), B.load("person_links.json"), B.load("dramas.json"), B.load("drama_works.json"), B.load("ties.json"), B.load("roles.json"))
    out = dict(people=collect_people(g, B.People(B.load("person_links.json"))), films=collect_films(g))
    (B.DATA / "casting.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    for w, x in sorted(out["films"].items(), key=lambda z: -z[1].get("관객", 0)):
        if "관객" in x:
            print(f"{x['관객']:>12,}", w, x["개봉"], x["관객_출처"])


if __name__ == "__main__":
    main()
