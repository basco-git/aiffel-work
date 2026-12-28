"""KOBIS로 새로 들어온 인물과, 두 편 이상 나왔는데 성별이 빈 배우의 성별과 생존 여부를 위키백과 분류에서 찾는다.

이름이 같은 다른 사람의 문서를 붙이지 않도록, 문서의 출생 연도가 KOBIS와 1년 안에서 맞고 영화·방송 관련 분류가 있을 때만 쓴다.
"""
import collections
import json
import re
import sys

import build_graph as B
import collect_casting as K
import collect_dramas as D


def pick(cats, birth):
    """문서 분류가 그 사람의 것이면 성별과 생존 여부를 돌려준다."""
    c = " ".join(cats)
    b = re.search(r"(\d{4})년 출생", c)
    if not birth or not b or abs(int(b[1]) - birth) > 1 or not re.search("배우|영화 감독|영화감독|가수|모델|희극인|방송", c):
        return None
    s = {x for w, x in (("여자|여배우|여성", "여성"), ("남자|남배우|남성", "남성")) if re.search(w, c)}
    d = re.search(r"((?:19|20)\d\d)년 사망", c)
    return dict(성별=s.pop() if len(s) == 1 else "", 생존=f"{d[1]}년 사망" if d else "생존" if "살아있는 사람" in c else "미확인")


def impossible(out, g):
    """사망하고 6년이 지난 뒤에도 출연·연출작이 있으면 이름과 나이가 비슷한 다른 사람의 문서다(유작은 몇 년 늦게 개봉하기도 한다)."""
    last = collections.defaultdict(int)
    for e in g["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            last[e["h"]] = max(last[e["h"]], g["works"][e["t"]]["year"] or 0)
    return [n for n, x in out.items() if "사망" in x["생존"] and last[n] > int(x["생존"][:4]) + 6]


def by_films(g, out):
    """출연작이 5편 이상인데 성별이 빈 배우. 출생 연도 표기가 달라도 문서에 그 배우의 출연작이 둘 이상 있으면 같은 사람으로 본다."""
    sex, films = {e["h"] for e in g["edges"] if e["r"] == "HAS_GENDER"}, collections.defaultdict(set)
    for e in g["edges"]:
        if e["r"] == "ACTED_IN":
            films[e["h"]].add(re.sub(r"\s*\(.*", "", e["t"]))
    names = [n for n, ws in films.items() if len(ws) >= 5 and n not in sex and not out.get(n, {}).get("성별")]
    plain, squash = lambda n: re.sub(r"\s*\(.*", "", n), lambda s: re.sub(r"[\s:：,\-–]", "", s)
    pages = D.fetch(sorted({plain(n) + k for n in names for k in ("", " (배우)")}))
    for n in names:
        for k in ("", " (배우)"):
            p = pages.get(plain(n) + k)
            if not p or sum(len(w) > 2 and squash(w) in squash(p["text"]) for w in films[n]) < 2:
                continue
            c = " ".join(re.findall(r"\[\[분류:([^\]|]+)", p["text"]))
            s = {x for w, x in (("여자|여배우|여성", "여성"), ("남자|남배우|남성", "남성")) if re.search(w, c)}
            d = re.search(r"((?:19|20)\d\d)년 사망", c)
            out[n] = dict(문서=p["title"], 성별=s.pop() if len(s) == 1 else "", 생존=f"{d[1]}년 사망" if d else "생존" if "살아있는 사람" in c else "미확인")
            break
    print("출연작으로 확인", len(names), "명 가운데", sum(n in out for n in names))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    g = B.load("graph/after.json")
    new = next(x["이름"] for x in g["log"] if x["처리"] == "KOBIS 출연진 추가")
    sex, acted = {e["h"] for e in g["edges"] if e["r"] == "HAS_GENDER"}, collections.Counter(e["h"] for e in g["edges"] if e["r"] == "ACTED_IN")
    path = B.DATA / "kobis_people.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() and "--all" not in sys.argv else {}
    if old:                                               # 이미 찾은 사람은 다시 묻지 않는다
        new = [n for n, k in acted.items() if k >= 2 and n not in sex and n not in old]
    birth = {e["h"]: e["props"]["birth_year"] for e in g["edges"] if e["r"] == "IN_AGE_GROUP"}
    plain = lambda n: re.sub(r"\s*\(.*", "", n)
    cand = {n: [f"{plain(n)}{k}" for k in ("", " (배우)", " (영화 감독)", " (감독)", " (가수)", f" ({birth[n]}년)")] for n in new if n in birth}
    cats = collections.defaultdict(set)
    for p in K.wiki_pages(sorted({t for ts in cand.values() for t in ts}), "categories", cllimit="max"):
        cats[p["title"]] |= {c["title"] for c in p.get("categories", [])}
    out = dict(old)
    for n, ts in cand.items():
        hit = [(t, x) for t in ts if (x := pick(cats.get(t, ()), birth[n]))]
        if hit:
            out[n] = dict(문서=hit[0][0], **hit[0][1])
    by_films(g, out)
    for n in impossible(out, g):
        print("다른 사람 문서라 뺌", n, out.pop(n))
    (B.DATA / "kobis_people.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print("새 인물", len(new), "출생 연도 있음", len(cand), "문서 확인", len(out), "성별", sum(bool(x["성별"]) for x in out.values()), "사망", [n for n, x in out.items() if "사망" in x["생존"]])


if __name__ == "__main__":
    main()
