"""영화진흥위원회 KOBIS(영화관입장권통합전산망)의 공개 목록에서 관객 수와 매출액을 받는다.

- 역대 박스오피스: 영화 구분(독립·예술/일반)과 국적으로 나눠 조건마다 200편. 누적 관객 수다.
- 연도별 박스오피스: 한국 영화를 해마다 50편. 그해에 든 관객만 센 값이라 누적보다 적을 수 있다.
- 제목과 개봉 연도가 맞는 후보는 KOBIS의 감독·배우 명단까지 받아, 우리 자료의 사람이 한 명이라도 있어야 같은 영화로 본다.
요청은 1초에 한 번만 보낸다.

실행: python collect_kobis.py(목록 받기, 약 1분 20초) → python collect_kobis.py match(사람 확인, 약 5분. 끊겨도 이어서 받는다) → python collect_kobis.py casts(출연진·장르, 약 11분) → python collect_kobis.py hits(빠진 흥행작, 약 18분)
"""
import datetime
import html
import http.cookiejar
import json
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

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


GROUP = {"1": "주연", "2": "조연", "3": "특별출연", "4": "우정출연"}      # 단역(5)은 받지 않는다


def film(code, page_token):
    """한 영화의 감독, 출연(주연~우정출연), 장르. 사람은 KOBIS 고유 코드로 구분하고 생일은 연도만 남긴다."""
    who = lambda r, **k: dict(이름=r["peopleNm"], 코드=r["peopleCd"], 출생=B.year((r.get("birYrMmdd") or "")[:4]), **k)
    cast = [who(r, 배역=(r.get("cast") or "").strip(), 구분=GROUP[r["actorGb"]]) for r in ask("searchMovActorLists.do", movieCd=code)
            if r.get("actorGb") in GROUP and r.get("peopleNm") and r.get("peopleCd") and not re.search("목소리|대역", r.get("cast") or "")]
    boss = [who(r) for r in ask("searchMovStaffLists.do", movieCd=code, mgmtMore="N") if r.get("roleNm") == "감독" and r.get("peopleNm") and r.get("peopleCd")]
    page = get(SITE + "mast/mvie/searchMovieDtl.do", dict(code=code, sType="", titleYN="Y", etcParam="", isOuterReq="false", CSRFToken=page_token), FORMER)
    m = re.search(r"요약정보(.*?)</dl>|요약정보(.{0,1500})", page, re.S)
    parts = [x.strip() for x in clean((m[1] or m[2]) if m else "").split("|")]
    genres = [re.sub(r"\(.*?\)", "", x).strip() for x in parts[2].split(",")] if len(parts) > 3 else []
    return dict(감독=boss, 출연=cast, 장르=[x for x in genres if x])


def casts():
    """확정한 영화의 감독·출연진·장르를 받는다. 우리 자료에 사람이 없던 영화는 제목과 개봉 연도가 같고 후보가 하나일 때만 더한다."""
    sys.stdout.reconfigure(encoding="utf-8")
    match_, films = B.load("kobis_match.json"), B.load("casting.json")["films"]
    after = B.load("graph/after.json")
    years = {w: d["year"] or films.get(w, {}).get("개봉") for w, d in after["works"].items() if d["kind"] == "영화"}
    has = {e["t"] for e in after["edges"] if e["r"] in ("ACTED_IN", "DIRECTED")}
    for w, xs in candidates({w: y for w, y in years.items() if y and w not in has and w not in match_}, B.load("kobis_boxoffice.json")).items():
        if len(xs) == 1 and int(xs[0]["개봉일"][:4]) == years[w]:
            match_[w] = dict(xs[0], 확인=["제목·개봉 연도"], 출생={})
    path = B.DATA / "kobis_cast.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    page_token, lock, todo = token(get(FORMER)), threading.Lock(), [w for w in match_ if w not in out]

    def work(w):
        x = film(match_[w]["코드"], page_token)
        with lock:
            out[w] = x
            path.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
            print(len(out), "/", len(match_), w, [d["이름"] for d in x["감독"]], len(x["출연"]), x["장르"], flush=True)

    with ThreadPoolExecutor(2) as ex:                    # 두 줄로 나눠 받고, 줄마다 1초씩 쉰다
        list(ex.map(work, todo))
    (B.DATA / "kobis_match.json").write_text(json.dumps(match_, ensure_ascii=False, indent=0), encoding="utf-8")


HIT = 1_000_000                                          # 이 관객 수를 넘은 한국 영화는 과제 자료에 없어도 넣는다


def korean_hits(box, least=HIT):
    """한국 영화 가운데 관객이 least명 이상인 작품. 누적값인 '역대'가 있으면 그것을, 없으면 연도별 값을 더해 쓴다."""
    out = {}
    for x in box["연도별"]:
        old = out.get(x["코드"])
        out[x["코드"]] = dict(x, 목록="연도별", 관객=x["관객"] + (old["관객"] if old else 0), 매출액=x["매출액"] + (old["매출액"] if old else 0))
    out.update({x["코드"]: dict(x, 목록="역대") for x in box["역대"] if x.get("국적") == "K"})
    return sorted((x for x in out.values() if x["관객"] >= least), key=lambda x: -x["관객"])


def hits():
    """과제 자료에 없던 한국 흥행작의 감독·출연진·장르를 받는다. 같은 제목의 작품이 이미 있으면 연도나 사람이 맞을 때만 그 작품으로 본다."""
    sys.stdout.reconfigure(encoding="utf-8")
    after, done = B.load("graph/after.json"), {x["코드"] for x in B.load("kobis_match.json").values()}
    known = {plain(w): w for w, d in after["works"].items() if d["kind"] == "영화"}
    who = {}
    for e in after["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            who.setdefault(e["t"], set()).add(re.sub(r"\s*\(.*", "", e["h"]))
    taken = {n for e in after["edges"] for n in (e["h"], e["t"])}
    path = B.DATA / "kobis_hits.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    done |= {x["코드"] for x in out.values()}
    todo = [x for x in korean_hits(B.load("kobis_boxoffice.json")) if x["코드"] not in done]
    page_token, lock = token(get(FORMER)), threading.Lock()

    def work(x):
        f, y = film(x["코드"], page_token), int(x["개봉일"][:4])
        with lock:
            w = known.get(plain(x["제목"]))
            same = w and (after["works"][w]["year"] == y or who.get(w, set()) & {p["이름"] for p in f["감독"] + f["출연"]})
            if not same:
                w = x["제목"] if x["제목"] not in taken and x["제목"] not in out else f"{x['제목']} ({y}년 영화)"
            out[w] = dict({k: x[k] for k in ("제목", "개봉일", "관객", "매출액", "코드", "목록")}, 확인=["한국 영화 흥행 목록"], 출생={}, 명단=f)
            path.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
            print(len(out), "/", len(todo), w, x["관객"], [d["이름"] for d in f["감독"]], len(f["출연"]), f["장르"], "(기존 작품)" if same else "", flush=True)

    with ThreadPoolExecutor(2) as ex:
        list(ex.map(work, todo))


# KOBIS 집계가 온전하지 않은 2003년 이전의 흥행작 후보. 관객 수는 위키백과 문서에서 확인된 것만 넣는다
CLASSICS = """장군의 아들 1990|결혼 이야기 1992|투캅스 1993|서편제 1993|닥터 봉 1995|은행나무 침대 1996|접속 1997|편지 1997|약속 1998|8월의 크리스마스 1998
여고괴담 1998|쉬리 1999|주유소 습격사건 1999|텔 미 썸딩 1999|인정사정 볼 것 없다 1999|해피 엔드 1999|공동경비구역 JSA 2000|반칙왕 2000|비천무 2000|단적비연수 2000|리베라 메 2000
친구 2001|엽기적인 그녀 2001|신라의 달밤 2001|조폭 마누라 2001|달마야 놀자 2001|킬러들의 수다 2001|두사부일체 2001|화산고 2001|무사 2001|선물 2001|번지점프를 하다 2001|봄날은 간다 2001
가문의 영광 2002|집으로 2002|광복절 특사 2002|공공의 적 2002|색즉시공 2002|몽정기 2002|폰 2002|YMCA 야구단 2002|오아시스 2002|라이터를 켜라 2002|2009 로스트 메모리즈 2002|취화선 2002|울랄라 씨스터즈 2002|재밌는 영화 2002|복수는 나의 것 2002|품행제로 2002
살인의 추억 2003|동갑내기 과외하기 2003|스캔들 2003|올드보이 2003|장화, 홍련 2003|황산벌 2003|오! 브라더스 2003|선생 김봉두 2003|위대한 유산 2003|클래식 2003|싱글즈 2003|조폭 마누라 2 2003|첫사랑 사수 궐기대회 2003|바람난 가족 2003|와일드카드 2003|지구를 지켜라 2003|낭만자객 2003|천년호 2003|실미도 2003"""


def classics():
    sys.stdout.reconfigure(encoding="utf-8")
    url, path = SITE + "mast/mvie/searchMovieList.do", B.DATA / "kobis_classics.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    t, detail = token(get(url)), token(get(FORMER))
    for item in re.split(r"[|\n]", CLASSICS):
        title, y = item.rsplit(" ", 1)
        if item in out:
            continue
        rows = []
        for r in re.findall(r"<tr.*?</tr>", get(url, dict(CSRFToken=t, sMovName=title, curPage=1, sPrdtYearS=int(y) - 1, sPrdtYearE=y), url), re.S):
            td, code = [clean(x) for x in re.findall(r"<td.*?</td>", r, re.S)], re.search(r"mstView\('movie','(\w+)'", r)
            if code and len(td) > 8 and "한국" in td[4] and "장편" in td[5] and td[3].isdigit() and abs(int(td[3]) - int(y)) <= 1:
                rows.append((td[0], code[1], int(td[3]), td[8]))
        exact = [x for x in rows if B.norm(x[0]) == B.norm(title)] or [x for x in rows if B.norm(x[0]).startswith(B.norm(title))]
        if len(exact) != 1:
            print("확인 필요", item, rows[:6], flush=True)
            continue
        f = film(exact[0][1], detail)
        out[item] = dict(제목=exact[0][0], 연도=int(y), 코드=exact[0][1], 명단=f)
        path.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
        print(len(out), item, "→", exact[0], len(f["출연"]), f["장르"], flush=True)


# 배급사 문서에만 이름이 나와 사람과 연도가 없던 작품. KOBIS 영화 정보의 배급사가 CJ로 같아 한 작품으로 본다(2026-12-28 확인)
SAME_BY_COMPANY = {"인천상륙작전", "마스터", "타워"}


# 본문에만 적혀 있어 직접 읽고 옮긴 관객 수(2026-12-28)
QUOTED = {"가문의 영광": (5_050_000, "505만명의 흥행기록을 달성했으며"), "살인의 추억": (5_230_000, "523만명의 관객 수를 기록한 바 있"),
          "장화, 홍련": (3_146_217, "전국 3,146,217명의 관객을 동원하여")}


def merge():
    """hits와 classics로 받은 작품을 kobis_match.json과 kobis_cast.json에 합친다. 이미 있는 영화는 건드리지 않는다."""
    import collect_casting as K
    sys.stdout.reconfigure(encoding="utf-8")
    match_, cast, after = B.load("kobis_match.json"), B.load("kobis_cast.json"), B.load("graph/after.json")
    have = {x["코드"]: w for w, x in match_.items()}
    films, who = {}, {}
    for w, d in after["works"].items():
        if d["kind"] == "영화":
            films.setdefault(plain(w), []).append(w)
    for e in after["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            who.setdefault(e["t"], set()).add(re.sub(r"\s*\(.*", "", e["h"]))
    taken = {n for e in after["edges"] for n in (e["h"], e["t"])} | set(match_)

    def name(title, y, crew):
        """그래프의 같은 제목 가운데 사람이나 연도가 맞는 작품의 이름. 없으면 새 이름을 짓는다."""
        names = {p["이름"] for p in crew["감독"] + crew["출연"]}
        olds = [w for w in films.get(plain(title), []) if w not in match_]
        same = [w for w in olds if who.get(w, set()) & names] or [w for w in olds if after["works"][w]["year"] == y] or [w for w in olds if w in SAME_BY_COMPANY]
        w = same[0] if same else title if title not in taken else f"{title} ({y}년 영화)"
        taken.add(w)
        return w

    for x in B.load("kobis_hits.json").values():
        if x["코드"] not in have:
            w = name(x["제목"], int(x["개봉일"][:4]), x["명단"])
            cast[w], match_[w] = x["명단"], dict({k: v for k, v in x.items() if k != "명단"}, 추가=True)
            have[x["코드"]] = w
    edges, classic = [], set()
    for item, x in B.load("kobis_classics.json").items():
        w = have.get(x["코드"])
        if not w:
            w = name(x["제목"], x["연도"], x["명단"])
            # 관객 수는 비워 둔다(2003년 이전은 KOBIS 집계가 온전하지 않다)
            match_[w] = dict(제목=x["제목"], 개봉일=f"{x['연도']}-01-01", 관객=0, 매출액=0, 코드=x["코드"], 목록="", 확인=["제목·제작 연도"], 출생={}, 추가=True)
            have[x["코드"]] = w
        cast.setdefault(w, x["명단"])
        classic.add(w)
    edges = [dict(h=p["이름"], r=r, t=w) for w, x in match_.items() if x.get("추가") or w in classic for r, k in (("DIRECTED", "감독"), ("ACTED_IN", "출연")) for p in cast[w][k]]
    old_films = K.collect_films(dict(edges=edges, works={e["t"]: dict(kind="영화", year=int(match_[e["t"]]["개봉일"][:4]), 제목=match_[e["t"]]["제목"]) for e in edges}))
    for w, (n, quote) in QUOTED.items():
        if w in old_films:
            old_films[w].update(관객=n, 관객_출처=f"위키백과 '{old_films[w]['문서']}' 본문: {quote}")
    for w, x in old_films.items():                        # 2010년부터는 KOBIS 집계가 온전하므로 위키백과의 관객 수를 쓰지 않는다
        if match_[w]["개봉일"] >= "2010":
            x.pop("관객", None), x.pop("관객_출처", None)
    for name, d in (("kobis_match", match_), ("kobis_cast", cast), ("added_films", old_films)):
        (B.DATA / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    print("작품", len(match_), "위키 문서", len(old_films), "출연진", len(cast), "옛 영화 관객 수", {w: x["관객"] for w, x in old_films.items() if "관객" in x})
    print("옛 영화 중 관객 수 없음", [w for w in sorted(classic) if "관객" not in old_films.get(w, {})])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    form = lambda t, **k: dict(CSRFToken=t, loadEnd=0, searchType="search", **k)
    former, yearly, t = {}, {}, token(get(FORMER))
    for multi in "YN":
        for nation in "KF":
            for x in parse(get(FORMER, form(t, sMultiMovieYn=multi, sRepNationCd=nation), FORMER)):
                former[x["제목"], x["개봉일"]] = dict(x, 국적=nation)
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
    merge() if "merge" in sys.argv else classics() if "classics" in sys.argv else hits() if "hits" in sys.argv else casts() if "casts" in sys.argv else match() if "match" in sys.argv else main()
