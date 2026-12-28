"""영화진흥위원회 KOBIS(영화관입장권통합전산망)의 공개 목록에서 관객 수와 매출액을 받는다.

- 역대 박스오피스: 영화 구분(독립·예술/일반)과 국적으로 나눠 조건마다 200편. 누적 관객 수다.
- 연도별 박스오피스: 한국 영화를 해마다 50편. 그해에 든 관객만 센 값이라 누적보다 적을 수 있다.
- 제목과 개봉 연도가 맞는 후보는 KOBIS의 감독·배우 명단까지 받아, 우리 자료의 사람이 한 명이라도 있어야 같은 영화로 본다.
요청은 1초에 한 번만 보낸다.

실행: python collect_kobis.py(목록 받기, 약 1분 20초) → python collect_kobis.py match(사람 확인, 약 5분. 끊겨도 이어서 받는다)
"""
import datetime
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import build_graph as B

SITE = "https://www.kobis.or.kr/kobis/business/"
FORMER, YEARLY = SITE + "stat/boxs/findFormerBoxOfficeList.do", SITE + "stat/boxs/findYearlyBoxOfficeList.do"
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(url, form=None, referer=None, more=None):
    time.sleep(1)
    head = {"User-Agent": "study-script/1.0", **({"Referer": referer} if referer else {}), **(more or {})}
    data = urllib.parse.urlencode(form).encode() if form else None
    return OPENER.open(urllib.request.Request(url, data, head), timeout=30).read().decode("utf-8", "replace")


def token(page):
    return re.findall(r'name="CSRFToken" value="([^"]+)"', page)[-1]


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse(page):
    """표 머리글 이름으로 열을 찾는다. 열이 바뀌면 조용히 틀린 값을 읽지 않고 멈춘다."""
    head = [clean(x).split(" ")[0] for x in re.findall(r"<th.*?</th>", page, re.S)]
    at = {k: head.index(k) for k in ("영화명", "개봉일", "매출액", "관객수")}
    out = []
    for r in re.findall(r"<tr.*?</tr>", page, re.S):
        td = re.findall(r"<td.*?</td>", r, re.S)
        if len(td) < len(head):
            continue
        v = {k: clean(td[i]) for k, i in at.items()}
        code = re.search(r"mstView\(\s*'movie'\s*,\s*'(\w+)'", r)
        out.append(dict(제목=v["영화명"], 개봉일=v["개봉일"], 관객=int(v["관객수"].replace(",", "")), 매출액=int(v["매출액"].replace(",", "")), 코드=code[1] if code else ""))
    return out


def plain(title):
    return B.norm(re.sub(r"\s*\(.*", "", title))


def candidates(films, box):
    """제목이 같고 개봉 연도가 1년 안에 드는 KOBIS 영화. 우리 쪽 연도를 모르면 제목만 본다."""
    by = {}
    for src in ("연도별", "역대"):                      # 누적값인 '역대'가 있으면 그것을 쓴다
        for x in box[src]:
            old = by.setdefault(B.norm(x["제목"]), {}).get(x["개봉일"])
            if src == "연도별" and old:                  # 해를 넘겨 상영한 영화는 더한다
                x = dict(x, 관객=old["관객"] + x["관객"], 매출액=old["매출액"] + x["매출액"])
            by[B.norm(x["제목"])][x["개봉일"]] = dict(x, 목록=src)
    out = {}
    for w, year in films.items():
        xs = [x for d, x in by.get(plain(w), {}).items() if d[:4].isdigit() and (not year or abs(int(d[:4]) - year) <= 1)]
        if xs:
            out[w] = xs
    return out


def ask(page, **form):
    return json.loads(get(SITE + "mast/mvie/" + page, form, FORMER, {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}).strip() or "[]")


def same_people(code, ours, cache):
    """우리 자료의 사람 가운데 KOBIS 명단에도 있는 사람. 배우로 확인되면 감독 명단은 받지 않는다."""
    c = cache.setdefault(code, {})
    if "배우" not in c:
        actors = {}
        for r in ask("searchMovActorLists.do", movieCd=code):
            y = B.year((r.get("birYrMmdd") or "")[:4])               # 생일은 저장하지 않는다
            for n in {r.get("peopleNm"), r.get("actorNm")} - {None, ""}:
                actors.setdefault(n, set()).add(y)
        # 한 영화에 이름이 같은 배우가 둘이면 누구인지 알 수 없어 연도를 비운다
        c["배우"] = {n: next(iter(ys)) if len(ys) == 1 else None for n, ys in actors.items()}
    if not ours & set(c["배우"]) and "감독" not in c:
        c["감독"] = sorted({r["peopleNm"] for r in ask("searchMovStaffLists.do", movieCd=code, mgmtMore="N") if r.get("roleNm") == "감독" and r.get("peopleNm")})
    return sorted(ours & {*c["배우"], *c.get("감독", [])})


def match():
    sys.stdout.reconfigure(encoding="utf-8")
    g, films = B.load("graph/after.json"), B.load("casting.json")["films"]
    years = {w: d["year"] or films.get(w, {}).get("개봉") for w, d in g["works"].items() if d["kind"] == "영화"}
    who = {}
    for e in g["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            who.setdefault(e["t"], set()).add(re.sub(r"\s*\(.*", "", e["h"]))
    path = B.DATA / "cache" / "kobis_people.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    out, no = {}, []
    get(FORMER)
    for w, xs in candidates(years, B.load("kobis_boxoffice.json")).items():
        if w not in who:                                  # 감독도 배우도 모르는 영화는 확인할 길이 없다
            continue
        ok = []
        for x in xs:
            if same := same_people(x["코드"], who[w], cache):
                n = cache[x["코드"]]
                ok.append(dict(x, 확인=same[:5], 출생={p: n["배우"][p] for p in same if n["배우"].get(p)}))
        path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        if len(ok) == 1:
            out[w] = ok[0]
        else:
            no.append((w, years[w], sorted(who.get(w, ()))[:4], [(x["개봉일"], cache[x["코드"]].get("감독"), list(cache[x["코드"]]["배우"])[:4]) for x in xs]))
        print(len(out), len(no), w, ok[0]["확인"] if ok else "확인 안 됨", flush=True)
    (B.DATA / "kobis_match.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print("확정", len(out), "확인 안 됨", len(no))
    for x in no:
        print("  ", str(x)[:300])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    form = lambda t, **k: dict(CSRFToken=t, loadEnd=0, searchType="search", **k)
    former, yearly, t = {}, {}, token(get(FORMER))
    for multi in "YN":
        for nation in "KF":
            for x in parse(get(FORMER, form(t, sMultiMovieYn=multi, sRepNationCd=nation), FORMER)):
                former[x["제목"], x["개봉일"]] = x
    t = token(get(YEARLY))
    for y in range(2004, datetime.date.today().year + 1):
        rows = parse(get(YEARLY, form(t, sSearchYearFrom=y, sMultiMovieYn="", sRepNationCd="K"), YEARLY))
        print(y, len(rows), rows[0]["제목"] if rows else "", flush=True)
        for x in rows:
            yearly.setdefault((x["제목"], x["개봉일"]), []).append(dict(x, 연도=y))
    out = dict(받은날=str(datetime.date.today()), 주소=[FORMER, YEARLY], 역대=list(former.values()), 연도별=[x for xs in yearly.values() for x in xs])
    (B.DATA / "kobis_boxoffice.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print("역대", len(former), "연도별", len(out["연도별"]))


if __name__ == "__main__":
    match() if "match" in sys.argv else main()
