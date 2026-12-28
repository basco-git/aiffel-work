"""주요 배우 10명의 드라마 목록을 한국어 위키백과에서 모은다.

1) 배우 문서와 '○○○의 작품 목록' 문서에서 드라마 목록을 읽는다.
2) 드라마 문서를 받아 출연진과 연출·제작사를 읽는다. 아직 방송하지 않은 작품은 뺀다.
MediaWiki API에 여러 제목을 한 번에 물어 요청 수를 줄이고, 요청 사이에 1초 쉰다.
"""
import collections
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import wiki_parse as W

ACTORS = ["고아성", "권해효", "김혜수", "마동석", "송강호", "유아인", "이병헌", "전도연", "최민식", "황정민"]
DATA = Path(__file__).parent / "data"
API = "https://ko.wikipedia.org/w/api.php?"


def call(q):
    """API를 한 번 부른다. 받은 응답은 data/cache에 남겨 다시 돌려도 서버에 묻지 않는다."""
    url = API + urllib.parse.urlencode(q)
    f = DATA / "cache" / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "study-script/1.0"})
            r = json.load(urllib.request.urlopen(req, timeout=30))
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            wait = int(e.headers.get("Retry-After") or 10)
            print(f"요청이 많아 {wait}초 기다립니다", flush=True)
            time.sleep(wait)
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    time.sleep(1)
    return r


def fetch(titles):
    """제목 → {title, revid, text}. 넘겨주기 문서는 요청한 제목으로도 찾을 수 있게 한다."""
    pages = {}
    for i in range(0, len(titles), 40):
        q = dict(action="query", titles="|".join(titles[i:i + 40]), prop="revisions", rvprop="content|ids",
                 rvslots="main", format="json", formatversion=2, redirects=1)
        cont = {}
        alias = {}
        while True:
            r = call({**q, **cont})
            for a in r["query"].get("normalized", []) + r["query"].get("redirects", []):
                alias[a["from"]] = a["to"]
            for p in r["query"]["pages"]:
                if "revisions" in p:
                    v = p["revisions"][0]
                    pages[p["title"]] = dict(title=p["title"], revid=v["revid"], text=v["slots"]["main"]["content"])
            if "continue" not in r:
                break
            cont = r["continue"]
        for a in alias:
            to = a
            while to in alias:
                to = alias[to]
            if to in pages:
                pages[a] = pages[to]
    return pages


def resolve(titles):
    """링크 대상 → 넘겨주기까지 따라간 문서 제목. 동음이의 문서면 '?'를 붙여 확정 근거로 쓰지 않는다."""
    out = {}
    titles = sorted(t for t in titles if t)
    for i in range(0, len(titles), 50):
        q = dict(action="query", titles="|".join(titles[i:i + 50]), prop="pageprops", ppprop="disambiguation",
                 format="json", formatversion=2, redirects=1)
        r = call(q)["query"]
        alias = {a["from"]: a["to"] for a in r.get("normalized", []) + r.get("redirects", [])}
        dab = {p["title"] for p in r["pages"] if "disambiguation" in p.get("pageprops", {})}
        for t in titles[i:i + 50]:
            to = t
            while to in alias:
                to = alias[to]
            out[t] = "?" + to if to in dab else to
    return out


def key(d):
    return re.sub(r"[\s\W_]", "", d["title"]).lower()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pages = fetch([t for a in ACTORS for t in (a, f"{a}의 작품 목록")])
    dramas = []
    for a in ACTORS:
        n = 0
        for t in (f"{a}의 작품 목록", a):
            if t not in pages:
                continue
            found = W.parse_dramas(pages[t]["text"])
            found = [d for d in found if d["year"] and int(d["year"]) <= date.today().year and "방송예정" not in d["note"]]
            for d in found:
                dramas.append(dict(actor=a, **d, source=pages[t]["title"], revid=pages[t]["revid"]))
            n = len(found)
            if n:
                break
        print(f"{a}: 드라마 {n}편 ({t})")

    group = collections.defaultdict(list)
    for d in dramas:
        group[key(d)].append(d)
    wp = fetch(sorted({d["link"] for d in dramas if d["link"]}))
    works = []
    for v in group.values():
        who = sorted({d["actor"] for d in v})
        page = next((wp[x] for d in v for x in [d["link"]] if x and x in wp), None)
        w = dict(title=v[0]["title"], years=sorted({d["year"] for d in v if d["year"]}), shared_by=who, page=None, revid=None,
                 directors=[], companies=[], channel="", year="", cast={})
        if page:
            s = page["text"]
            w.update(page=page["title"], revid=page["revid"], directors=W.names(W.infobox(s, "연출", "감독", "총감독")),
                     companies=W.names(W.infobox(s, "제작사")), channel=W.clean(W.infobox(s, "방송 채널", "채널", "방송 국가")),
                     year=W.year_of(W.clean(W.infobox(s, "방송 기간", "첫 방송일", "공개일"))), cast=W.parse_cast(s))
        works.append(w)
    (DATA / "dramas.json").write_text(json.dumps(dramas, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "drama_works.json").write_text(json.dumps(works, ensure_ascii=False, indent=1), encoding="utf-8")
    # 영화 문서(출발 자료 80건)의 사람 링크를 읽어, 이름이 같은 사람이 같은 문서를 가리키는지 확정한다
    triples = json.loads((DATA / "raw/triples.json").read_text(encoding="utf-8"))
    credit = [x for x in triples if x["r"] in ("ACTED_IN", "DIRECTED")]
    people = {x["h"] for x in credit}
    src = fetch(sorted({x["source"] for x in credit}))
    links = {}
    for name, page in src.items():
        for a, b in re.findall(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]", page["text"]):
            if (n := W.clean(b or a)) in people:
                links.setdefault(name, {}).setdefault(n, a.strip())
    drama = {c["link"] for w in works for n, c in w["cast"].items() if n in people}
    canon = resolve(drama | {t for v in links.values() for t in v.values()} | set(ACTORS))
    (DATA / "person_links.json").write_text(json.dumps(dict(by_source=links, canon=canon), ensure_ascii=False, indent=1), encoding="utf-8")
    print("사람 링크", len(canon), "개 확인")
    print("드라마 출연", len(dramas), "건, 드라마", len(works), "편, 출연진 확인", sum(bool(w["cast"]) for w in works), "편, 연출 확인",
          sum(bool(w["directors"]) for w in works), "편, 10명 중 2명 이상 겹침", sum(len(w["shared_by"]) > 1 for w in works), "편")


if __name__ == "__main__":
    main()
