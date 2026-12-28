"""영화 삼중항에 스키마 변경을 적용해 그래프 세 벌을 만든다.

- before : 받은 삼중항 그대로 (Person-ACTED_IN/DIRECTED->Film)
- schema : 같은 자료에 이름 확정 + SUPERVISED·PEER_OF 계산 (스키마 변경 효과만)
- after  : schema + 드라마 + 원문에서 다시 뽑은 VOUCHED·PLAYED_ROLE (자료 추가 효과까지)
"""
import collections
import itertools
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
NOW = 2026
DEFAULT_CAST = 30   # 전체 출연진을 모르는 작품의 가정 인원. 모르는 것을 '소규모'로 보지 않기 위해서다
HALF_LIFE = 15      # 15년 지나면 점수가 절반
CAMEO = re.compile(r"특별 ?출연|카메오|우정 ?출연|단역")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def norm(s):
    return re.sub(r"[\s\W_]", "", re.sub(r"\([^)]*\)", "", s)).lower()


def year(s):
    m = re.search(r"(19|20)\d\d", str(s or ""))
    return int(m[0]) if m else None


def before_graph(triples):
    seen = {}
    for x in triples:
        k = (x["h"], x["r"], x["t"])
        e = seen.setdefault(k, dict(h=x["h"], h_type=x["h_type"], r=x["r"], t=x["t"], t_type=x["t_type"], props={}, sources=[]))
        for a, b in (x["props"] or {}).items():
            if b not in (None, ""):
                e["props"].setdefault(a, b)
        if x["source"] not in e["sources"]:
            e["sources"].append(x["source"])
    return list(seen.values())


class People:
    """위키백과 링크가 가리키는 문서로 동명이인을 가른다."""

    def __init__(self, links):
        self.by, self.canon = links["by_source"], links["canon"]
        seen = collections.defaultdict(collections.Counter)
        for m in self.by.values():
            for n, l in m.items():
                p = self.page(l)
                if p:
                    seen[n][p] += 1
        self.seen = seen

    def page(self, link):
        p = self.canon.get(link, link)
        return "" if p.startswith("?") or p.endswith("(영화)") else p

    def main(self, name):
        """이름만 있을 때의 기본 문서. 이름과 같은 문서가 있으면 그것, 아니면 가장 많이 가리킨 것."""
        s = self.seen.get(name, {})
        return name if name in s else (max(s, key=s.get) if s else "")

    def film(self, name, source):
        p = self.page(self.by.get(source, {}).get(name, ""))
        m = self.main(name)
        return p if p and m and p != m else name

    def drama(self, name, link):
        """드라마 출연자가 영화 그래프의 같은 이름과 같은 문서일 때만 그 이름을 돌려준다."""
        p = self.page(link)
        return name if p and p in self.seen.get(name, {}) and p == self.main(name) else None


def resolve_works(triples, rules, log):
    """(원래 이름, 출처) → 확정된 작품 이름. 감독 → 제작사 → 연도 순으로 근거를 찾는다."""
    split = {r["이름"]: r for r in rules["작품_나누기"]}
    drop = {n for r in rules["작품_빼기"] for n in r["이름"]}
    info = collections.defaultdict(lambda: dict(감독=set(), 제작사=set()))
    for x in triples:
        if x["r"] == "DIRECTED" and x["t"] not in split:
            info[x["t"]]["감독"].add(x["h"])
        elif x["r"] == "ACTED_IN" and x["t"] not in split:
            info[x["t"]]
        elif x["r"] == "PRODUCED_OR_DISTRIBUTED_BY":
            info[x["h"]]["제작사"].add(norm(x["t"]))
    group = collections.defaultdict(list)
    for n in info:
        group[norm(n)].append(n)
    merged = {}
    for ns in group.values():
        if len(ns) < 2:
            continue
        ns.sort(key=lambda n: ("(" not in n, n))      # 연도가 붙은 이름을 대표로
        head = ns[0]
        for n in ns[1:]:
            by = next((k for k in ("감독", "제작사") if info[head][k] & info[n][k]), None)
            why = ", ".join(sorted(info[head][by] & info[n][by])) if by else ""
            if not by:
                r = next((r for r in rules["작품_합치기_연도"] if head in r["이름"] and n in r["이름"]), None)
                if r:
                    by, why = "연도", r["근거"]
            log.append(dict(처리="합침" if by else "확인 필요", 이름=[head, n], 근거종류=by or "없음", 근거=why))
            if by:
                merged[n] = head
    for r in rules["작품_합치기_문서"]:
        merged.update({n: r["이름"][0] for n in r["이름"][1:]})
        log.append(dict(처리="합침", 이름=r["이름"], 근거종류="위키 문서", 근거=r["근거"]))
    for r in rules["작품_나누기"]:
        log.append(dict(처리="나눔", 이름=list(r["출처별"].values()), 근거종류="연도", 근거=r["근거"]))
    for r in rules["작품_빼기"]:
        log.append(dict(처리="뺌", 이름=r["이름"], 근거종류="원문", 근거=r["근거"]))

    def f(name, source):
        if name in drop:
            return None
        if name in split:
            return split[name]["출처별"].get(source)
        return merged.get(name, name)
    return f


def closeness(y, cast_size, cameo, half_life=HALF_LIFE, cameo_weight=0.3):
    """작품 하나를 함께한 친밀도: 출연진이 적을수록, 최근일수록 높고 특별출연·단역이면 0.3배."""
    size = 1 / math.log2(max(cast_size, 2) + 1)
    recent = 0.5 ** (max(NOW - (y or NOW - 20), 0) / half_life)
    return size * recent * (cameo_weight if cameo else 1)


def with_kobis(casting, kobis, credits, log):
    """영화진흥위원회 자료로 빈 관객 수·개봉 연도·출생 연도를 채운다.

    관객 수는 두 출처 모두 실제보다 적을 수는 있어도(집계 누락, 상영 도중 기록) 많을 까닭은 드물어서 큰 값을 쓴다.
    출생 연도는 비어 있거나 5년 넘게 달라 다른 사람의 문서로 보일 때만 넣고, 영화마다 연도가 다르면 넣지 않는다.
    """
    films, people = {w: dict(x) for w, x in casting["films"].items()}, {n: dict(x) for n, x in casting["people"].items()}
    births, page = collections.defaultdict(set), {}
    for w, k in kobis.items():
        x, y = films.setdefault(w, {}), int(k["개봉일"][:4])
        x["개봉"] = x.get("개봉") or y
        if k["관객"] > x.get("관객", 0) and y >= 2004:      # 2003년 이전 개봉작은 일부 관객만 잡혀 있다
            src = "KOBIS 역대 박스오피스" if k["목록"] == "역대" else "KOBIS 연도별 박스오피스(50위에 든 해의 관객만 더한 값)"
            if x.get("관객"):
                log.append(dict(처리="관객 수 바꿈", 이름=[w], 근거종류=src, 근거=f"{x['관객']:,} → {k['관객']:,}"))
            x.update(관객=k["관객"], 관객_출처=src + (" · 2009년 이전은 집계가 덜 된 값" if y < 2010 else ""))
        x["매출액"] = k["매출액"] if y >= 2010 else None      # 관객 집계가 덜 된 해의 매출액은 쓰지 않는다
        for h, r, t in credits:
            b = k["출생"].get(re.sub(r"\s*\(.*", "", h)) if t == w and r == "ACTED_IN" else None
            if b:
                births[h].add(b)
                page[h] = k["제목"]
    for h, ys in births.items():
        x = people.setdefault(h, dict(문서="", 출생=None, 성별="", 출생_출처="", 성별_출처=""))
        if x.get("출생") and min(abs(x["출생"] - y) for y in ys) > 5:      # 이름만 같은 다른 사람의 문서다. 성별도 믿을 수 없다
            log.append(dict(처리="다른 사람 문서를 뺌", 이름=[h], 근거종류="KOBIS 출연진", 근거=f"{x['문서']} {x['출생']}년생 ≠ {page[h]} 출연 {sorted(ys)}년생"))
            x.update(출생=None, 성별="")
        if not x.get("사람아님") and not x.get("출생") and len(ys) == 1:
            x.update(출생=next(iter(ys)), 출생_출처="KOBIS 출연진", 출생_문서=page[h])
    return dict(films=films, people=people)


KOBIS_GENRE = {"멜로/로맨스": "로맨스", "SF": "Sf", "어드벤처": "모험", "사극": "역사"}


def add_kobis_cast(kobis_cast, credits, works, size, other, people, extra, log, same_people=None, other_people=None):
    """KOBIS의 감독·출연진·장르로 영화 문서가 없던 작품을 채운다.

    같은 사람인지는 이름이 아니라 KOBIS 고유 코드로 가린다. 이미 이어진 영화에서 이름이 맞는 사람의 코드를 알아낸 뒤,
    같은 코드가 나오는 다른 영화를 잇는다. 코드를 모르면 출생 연도가 1년 안에서 맞을 때만 잇고, 아니면 넣지 않는다.
    새 인물은 감독, 주연, 그리고 단역이 아닌 역으로 3편 이상 나온 배우만 더한다.
    이름은 같지만 KOBIS 코드가 다르거나 출생 연도가 5년 넘게 다르면 "이름 (○○○○년생)"으로 따로 넣는다.
    만화영화의 목소리 출연은 함께 촬영한 것이 아니라서, 다큐멘터리 출연자는 배우가 아니라서 넣지 않는다.
    """
    plain = lambda n: re.sub(r"\s*\(.*", "", n)
    birth = lambda n: people.get(n, {}).get("출생")
    rows = [(w, r, p) for w, x in kobis_cast.items() if w in works for r, ps in (("DIRECTED", x["감독"]), ("ACTED_IN", x["출연"])) for p in ps
            if r == "DIRECTED" or not {"애니메이션", "다큐멘터리"} & set(x["장르"])]
    films_of = collections.defaultdict(set)
    for w, r, p in rows:
        if r == "ACTED_IN":
            films_of[p["코드"]].add(w)
    nodes, code = collections.defaultdict(set), collections.defaultdict(set)
    for n, _, _ in credits:
        nodes[plain(n)].add(n)
    for w, r, p in rows:
        for n in nodes.get(p["이름"], ()):
            if (n, r, w) in credits and not (birth(n) and p["출생"] and abs(birth(n) - p["출생"]) > 5):
                code[n].add(p["코드"])
    mixed = {n for n, cs in code.items() if len(cs) > 1}
    node = {next(iter(cs)): n for n, cs in code.items() if n not in mixed}
    for n, x in (same_people or {}).items():             # 기존 출연·연출작을 직접 확인해 같은 사람으로 정한 것
        node.setdefault(x["코드"], n)
        code[n].add(x["코드"])
    new, skipped = {}, {}
    for w, r, p in sorted(rows, key=lambda z: (z[1] == "ACTED_IN" and z[2]["구분"] != "주연", z[0])):      # 주연·감독을 먼저 정한다
        if p["코드"] in node:
            continue
        same = nodes.get(p["이름"], set())
        near = [n for n in same if birth(n) and p["출생"] and abs(birth(n) - p["출생"]) <= 1 and n not in code]
        if len(near) == 1:
            node[p["코드"]] = near[0]
            code[near[0]].add(p["코드"])
        elif (r == "DIRECTED" or p["구분"] == "주연" or len(films_of[p["코드"]]) >= 3) and (
                not same or p["출생"] and all(code[n] and n not in mixed or birth(n) and abs(birth(n) - p["출생"]) > 5 for n in same)
                or p["코드"] in (other_people or ())):
            name = p["이름"] if not same else f"{p['이름']} ({p['출생']}년생)" if p["출생"] else f"{p['이름']} ({'영화 감독' if r == 'DIRECTED' else '영화배우'})"
            node[p["코드"]] = name
            nodes[p["이름"]].add(name)
            code[name].add(p["코드"])
            new[name] = p["출생"]
            x = extra.get(name, {})
            people[name] = dict(문서=x.get("문서", ""), 출생=p["출생"], 성별=x.get("성별", ""), 출생_출처="KOBIS 출연진", 성별_출처="위키백과 분류", 출생_문서=w)
        elif same:
            skipped.setdefault(p["코드"], (p["이름"], w, r, p.get("구분"), p["출생"], [(n, birth(n)) for n in sorted(same)]))
    added = 0
    for w, r, p in rows:
        n = node.get(p["코드"])
        if not n:
            continue
        x = people.setdefault(n, dict(문서="", 출생=None, 성별="", 출생_출처="", 성별_출처=""))
        if p["출생"] and not x.get("출생") and not x.get("사람아님"):
            x.update(출생=p["출생"], 출생_출처="KOBIS 출연진", 출생_문서=w)
        note = p.get("구분") if p.get("구분") in ("특별출연", "우정출연") else ""
        old = credits.get((n, r, w))
        if old:
            if r == "ACTED_IN" and p["배역"] and not old["props"].get("character"):
                old["props"]["character"] = p["배역"]
            if note and not old["props"].get("note"):
                old["props"]["note"] = note
            continue
        credits[(n, r, w)] = dict(props={k: v for k, v in (("character", p.get("배역")), ("note", note)) if v}, sources=["KOBIS 출연진"])
        added += 1
    for n, x in extra.items():                            # 이미 있던 배우의 빈 성별
        if n in people and x.get("성별") and not people[n].get("성별") and not people[n].get("사람아님"):
            people[n].update(성별=x["성별"], 성별_출처="위키백과 분류", 문서=people[n].get("문서") or x["문서"])
    for w, x in kobis_cast.items():
        if w in works:
            if x["출연"]:
                size[w] = len(x["출연"])                # 단역을 뺀 실제 출연진 수
            other += [dict(h=w, h_type="Work", r="HAS_GENRE", t=KOBIS_GENRE.get(k, k), t_type="Genre", props={}, sources=["KOBIS 영화 정보"]) for k in x["장르"]]
    log.append(dict(처리="KOBIS 출연진 추가", 이름=sorted(new), 근거종류="KOBIS 고유 코드", 근거=f"출연·연출 {added}건, 새 인물 {len(new)}명. 이름은 같지만 같은 사람인지 확인하지 못해 뺀 사람 {len(skipped)}명",
                    확인필요=[dict(이름=v[0], 코드=c, 작품=v[1], 후보=[n for n, _ in v[5]]) for c, v in skipped.items() if v[3] in ("주연", None)]))
    return skipped


def after_graph(triples, rules, links, dramas=None, drama_works=None, ties=None, roles=None, casting=None, kobis=None, kobis_cast=None, kobis_people=None):
    log = []
    dubs = load("dub_casts.json")
    voice = [x for x in triples if x["r"] == "ACTED_IN" and x["h"] in dubs.get(x["source"], [])]
    triples = [x for x in triples if x not in voice]
    log.append(dict(처리="뺌", 이름=sorted({x["h"] for x in voice}), 근거종류="원문", 근거=f"더빙 성우·화면해설 목록에만 나오는 출연 {len(voice)}건. 함께 촬영한 사람이 아니다"))
    people, work = People(links), resolve_works(triples, rules, log)
    works, credits, other = {}, {}, []
    own = {}
    for x in triples:
        person_first = x["r"] in ("ACTED_IN", "DIRECTED")
        film = x["t"] if person_first else x["h"] if x["h_type"] == "Film" else None
        w = work(film, x["source"]) if film else None
        if film and not w:
            continue
        if film:
            d = works.setdefault(w, dict(kind="영화", year=None))
            m = re.search(r"\((\d{4})", film) or re.search(r"\((\d{4})", w)
            y = (int(m[1]) if m else None) or (year(x["props"].get("year")) if person_first else None)
            d["year"] = d["year"] or y
            if x["r"] == "ACTED_IN" and norm(x["source"]) == norm(film):
                own.setdefault(w, set()).add(x["h"])
        h = people.film(x["h"], x["source"]) if x["h_type"] == "Person" else w
        if h != x["h"] and x["h_type"] == "Person" and (e := dict(처리="사람 나눔", 이름=[x["h"], h], 근거종류="위키 링크", 근거=f"{x['source']} 문서의 링크")) not in log:
            log.append(e)
        t = w if person_first else x["t"]
        if person_first:
            c = credits.setdefault((h, x["r"], t), dict(props={}, sources=[]))
            for a, b in (x["props"] or {}).items():
                if b not in (None, ""):
                    c["props"].setdefault(a, b)
            if x["source"] not in c["sources"]:
                c["sources"].append(x["source"])
        else:
            other.append(dict(h=h, h_type="Work" if film else "Person", r=x["r"], t=t, t_type=x["t_type"], props=x["props"] or {}, sources=[x["source"]]))
    size = {w: len(v) for w, v in own.items()}

    if dramas:
        known = {h for h, _, _ in credits}
        directors = {h for h, r, _ in credits if r == "DIRECTED"}
        byname = collections.defaultdict(list)
        for d in dramas:
            # 같은 문서를 가리키면 시작 연도 표기가 달라도 한 작품이다
            byname[(norm(d["title"]), d["link"] or d["year"])].append(d)
        info = {(norm(w["title"]), y): w for w in drama_works for y in w["years"]}
        skipped = 0
        for (k, _), ds in byname.items():
            y = min(d["year"] for d in ds)
            w = info.get((k, y))
            name = f"{ds[0]['title']} ({y} 드라마)"
            works[name] = dict(kind="드라마", year=int(y))
            src = w and w["page"]
            for d in ds:
                credits[(d["actor"], "ACTED_IN", name)] = dict(props=dict(character=d["role"], note=d["note"], channel=d["channel"]), sources=[d["source"]])
            # 단막극 묶음처럼 여러 작품이 한 문서를 쓰면 출연진을 섞지 않는다
            if not w or norm(re.sub(r"\(.*?\)", "", w["page"] or "")) != k:
                continue
            size[name] = max(len(w["cast"]), 2) if w["cast"] else None
            for n, c in w["cast"].items():
                if n not in known or (n, "ACTED_IN", name) in credits:
                    continue
                if not people.drama(n, c["link"]):
                    skipped += 1
                    continue
                credits[(n, "ACTED_IN", name)] = dict(props=dict(character=c["role"]), sources=[src])
            for n in w["directors"]:
                n2 = n if n not in known or n in directors else f"{n} (드라마 연출)"
                credits[(n2, "DIRECTED", name)] = dict(props={}, sources=[src])
        log.append(dict(처리="드라마 출연 제외", 이름=[], 근거종류="위키 링크", 근거=f"영화 그래프의 같은 이름과 같은 사람인지 확인되지 않아 뺀 출연 {skipped}건"))

    if casting:
        unreal = {n for n, x in casting["people"].items() if x.get("사람아님")}
        for k in [k for k in credits if k[0] in unreal]:
            del credits[k]
        log.append(dict(처리="뺌", 이름=sorted(unreal), 근거종류="위키데이터", 근거="배우가 아니라 작품 속 인물이나 단체의 문서다"))
        for w, k in (kobis or {}).items():                # 과제 자료에 없던 흥행작
            if k.get("추가"):
                works.setdefault(w, dict(kind="영화", year=int(k["개봉일"][:4])))
        casting = with_kobis(casting, kobis or {}, credits, log)
        for w, x in casting["films"].items():
            if w in works and x.get("개봉"):
                works[w]["year"] = works[w]["year"] or x["개봉"]
        if kobis_cast:
            add_kobis_cast(kobis_cast, credits, works, size, other, casting["people"], kobis_people or {}, log, rules.get("KOBIS_같은_사람"), rules.get("KOBIS_다른_사람"))
    cast, boss = collections.defaultdict(dict), collections.defaultdict(set)
    for (h, r, t), c in credits.items():
        if r == "ACTED_IN":
            cast[t][h] = c["props"]
        else:
            boss[t].add(h)
    edges = [dict(h=h, h_type="Person", r=r, t=t, t_type="Work", props=c["props"], sources=c["sources"]) for (h, r, t), c in credits.items()]
    peer, sup = collections.defaultdict(list), collections.defaultdict(list)
    for t, members in cast.items():
        y, n = works[t]["year"], max(size.get(t) or DEFAULT_CAST, len(members))
        works[t]["cast_size"] = n                 # 화면에서 기준을 바꿔 친밀도를 다시 계산할 때 쓴다
        cam = {a: bool(CAMEO.search(str(p.get("note", "")) + str(p.get("character", "")))) for a, p in members.items()}
        for a, b in itertools.combinations(sorted(members), 2):
            peer[(a, b)].append((t, closeness(y, n, cam[a] or cam[b])))
        for d in boss[t]:
            for a in members:
                if a != d:
                    sup[(d, a)].append((t, closeness(y, 2, cam[a])))
    for rel, pairs in (("SUPERVISED", sup), ("PEER_OF", peer)):
        for (a, b), ws in pairs.items():
            edges.append(dict(h=a, h_type="Person", r=rel, t=b, t_type="Person", sources=[],
                              props=dict(count=len(ws), works=[w for w, _ in ws], closeness=round(sum(s for _, s in ws), 4))))
    vouch = collections.defaultdict(list)
    for x in ties or []:
        vouch[(x["giver"], x["receiver"])].append(x)
    for (a, b), xs in vouch.items():
        edges.append(dict(h=a, h_type="Person", r="VOUCHED", t=b, t_type="Person", sources=sorted({x["source"] for x in xs}),
                          props=dict(kinds=sorted({x["kind"] for x in xs}), quotes=[x["quote"] for x in xs])))
    played = collections.defaultdict(list)
    for x in roles or []:
        played[(x["actor"], x["type"])].append(x)
    for (a, k), xs in played.items():
        edges.append(dict(h=a, h_type="Person", r="PLAYED_ROLE", t=k, t_type="RoleType", sources=[],
                          props=dict(count=len(xs), works=[x["work"] for x in xs], characters=[x["character"] for x in xs], cues=[x["cue"] for x in xs])))
    if casting:
        there = {k[0] for k in credits}
        for n, x in casting["people"].items():
            if n not in there or x.get("사람아님"):
                continue
            add = lambda r, t, kind, src, page, **p: edges.append(dict(h=n, h_type="Person", r=r, t=t, t_type=kind, props=p, sources=[f"{src}: {page}"]))
            if x["성별"]:
                add("HAS_GENDER", x["성별"], "Gender", x["성별_출처"], x["문서"])
            if x["출생"]:
                age = NOW - x["출생"]
                add("IN_AGE_GROUP", f"{age // 10 * 10}대" if age < 100 else "100세 이상", "AgeGroup", x["출생_출처"], x.get("출생_문서") or x["문서"], birth_year=x["출생"], age=age)
        for w, x in casting["films"].items():
            if w in works and x.get("관객"):
                n = x["관객"]
                tier = "천만 영화" if n >= 1e7 else "관객 500만 이상" if n >= 5e6 else "관객 100만 이상" if n >= 1e6 else "관객 100만 미만"
                edges.append(dict(h=w, h_type="Work", r="DREW", t=tier, t_type="HitTier", props=dict(audience=n, **({"sales": x["매출액"]} if x.get("매출액") else {})), sources=[x["관객_출처"]]))
    uniq = {}                                     # before와 같은 기준(주어·관계·목적어)으로 중복을 합친다
    for e in other:
        k = (e["h"], e["r"], e["t"])
        if k in uniq:
            uniq[k]["sources"] = sorted(set(uniq[k]["sources"] + e["sources"]))
            uniq[k]["props"] = {**e["props"], **uniq[k]["props"]}
        else:
            uniq[k] = e
    return dict(edges=edges + list(uniq.values()), works=works, log=log)


def stats(edges):
    nodes = {(e["h_type"], e["h"]) for e in edges} | {(e["t_type"], e["t"]) for e in edges}
    c = collections.Counter(e["r"] for e in edges)
    c["_노드"], c["_관계"] = len(nodes), len(edges)
    c.update({f"노드:{t}": n for t, n in collections.Counter(t for t, _ in nodes).items()})
    return dict(c)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    t, rules, links = load("raw/triples.json"), load("name_rules.json"), load("person_links.json")
    casting = load("casting.json")
    if (DATA / "added_films.json").exists():             # 과제 자료에 없던 흥행작의 위키백과 문서와 2009년 이전 관객 수
        more = load("added_films.json")
        casting["films"] = {w: {**more.get(w, {}), **casting["films"].get(w, {})} for w in {**more, **casting["films"]}}
    graphs = dict(before=dict(edges=before_graph(t), works={}, log=[]), schema=after_graph(t, rules, links),
                  after=after_graph(t, rules, links, load("dramas.json"), load("drama_works.json"), load("ties.json"), load("roles.json"), casting, load("kobis_match.json"), load("kobis_cast.json"), load("kobis_people.json") if (DATA / "kobis_people.json").exists() else {}))
    (DATA / "graph").mkdir(exist_ok=True)
    for n, g in graphs.items():
        (DATA / f"graph/{n}.json").write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    st = {n: stats(g["edges"]) for n, g in graphs.items()}
    (DATA / "graph/stats.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in sorted(set().union(*st.values())):
        print(f"{k:32}", *(f"{s.get(k, 0):>7}" for s in st.values()))
    for e in graphs["after"]["log"]:
        print(e["처리"], e["이름"][:2], e["근거종류"], e["근거"][:70])


if __name__ == "__main__":
    main()
