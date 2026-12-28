"""캐스팅 보드의 계산: 조건에 맞는 후보 찾기, 배우 프로필, 후보끼리의 호흡, 보드 저장.

모두 그래프에서 읽는다. LLM을 부르지 않으므로 비용이 없다. 점수를 하나로 뭉치지 않고 근거를 나란히 보여 준다.
"""
import functools
import itertools
import json
import re

import agent as A

STAGES = ["검토", "평판조회", "제안", "확정"]
SORTS = ["역할 경험", "흥행", "수상", "출연작 수"]
ACTING = re.compile(r"연기|남우|여우|배우|주연|조연|신인(?!감독)")
CAMEO = re.compile(r"특별 ?출연|카메오|우정 ?출연|단역|목소리")
BOARD = A.ROOT / "data/board.json"


def award_key(name):
    """'청룡영화상'과 '청룡영화제', '대종상'과 '대종상 영화제'를 같은 상으로 본다."""
    return re.sub(r"영화제|영화상|시상식|\s", "", name).lower()


def unique_awards(xs):
    """이름 표기만 다른 같은 상을 한 번만 센다. 연도가 서로 다르면 다른 수상이다."""
    out = []
    for x in sorted(xs, key=lambda x: (x["연도"] == "", x["연도"])):
        same = [y for y in out if award_key(y["상"]) == award_key(x["상"]) and A.norm_name(y["부문"]) == A.norm_name(x["부문"]) and (not x["연도"] or x["연도"] == y["연도"])]
        if not same:
            out.append(x)
    return out


def short(w):
    return A.bare(w)


@functools.lru_cache(maxsize=2000)
def profile(name, graph="after"):
    """배우 한 사람의 캐스팅 정보. 확인하지 못한 값은 None이나 빈 목록이다."""
    g = A.graph(graph)
    p = dict(이름=name, 성별=None, 출생=None, 나이=None, 역할={}, 출연작=[], 흥행작=[], 연기상=[], 장르={}, 감독=set(), 생존=g.status.get(name, "미확인"), 삼중항=[])
    for e in g.by[name]:
        if e["h"] == name and e["r"] == "HAS_GENDER":
            p["성별"] = e["t"]
        elif e["h"] == name and e["r"] == "IN_AGE_GROUP":
            p["출생"], p["나이"] = e["props"]["birth_year"], e["props"]["age"]
        elif e["h"] == name and e["r"] == "PLAYED_ROLE":
            q = e["props"]
            p["역할"][e["t"]] = [dict(작품=w, 배역=c, 근거=u) for w, c, u in zip(q["works"], q["characters"], q["cues"])]
        elif e["h"] == name and e["r"] == "WON_AWARD" and ACTING.search(str(e["props"].get("category", ""))) and "감독" not in str(e["props"].get("category", "")):
            p["연기상"].append(dict(상=e["t"], 부문=e["props"]["category"], 연도=str(e["props"].get("year") or ""), 작품=str(e["props"].get("work") or "")))
        elif e["h"] == name and e["r"] == "ACTED_IN":
            w, cameo = e["t"], bool(CAMEO.search(str(e["props"].get("character", "")) + str(e["props"].get("note", ""))))
            p["출연작"].append(w)
            p["감독"] |= g.boss[w] - {name}
            for x in g.by[w]:
                if x["r"] == "HAS_GENRE" and x["h"] == w:
                    p["장르"].setdefault(x["t"], []).append(w)
                elif x["r"] == "DREW":
                    p["흥행작"].append(dict(작품=w, 관객=x["props"]["audience"], 매출액=x["props"].get("sales"), 출처=x["sources"][0], 특별출연=cameo))
                    p["삼중항"].append(x)
        else:
            continue
        p["삼중항"].append(e)
    p["흥행작"].sort(key=lambda x: -x["관객"])
    p["연기상"] = unique_awards(p["연기상"])
    p["연기상"].sort(key=lambda x: x["연도"], reverse=True)
    return p


def search(role="", gender="", age_min=None, age_max=None, award=None, min_audience=0, genre="", works_with="", sort="역할 경험", graph="after"):
    """조건을 모두 만족하는 후보, 성별·나이를 몰라 판단하지 못한 사람 이름, 근거 삼중항을 돌려준다."""
    g = A.graph(graph)
    near = {who for who, _ in g.relations(works_with)} if works_with else None
    typed = {e["t"] for e in g.edges if e["r"] == "PLAYED_ROLE"}
    texts = A.who_played(g, role if role in A.ROLE_WORDS else "말:" + role) if role and role not in typed else {}
    hits, unknown = [], []
    for name in sorted({e["h"] for e in g.edges if e["r"] == "ACTED_IN"}):
        p = profile(name, graph)
        if "사망" in p["생존"] or near is not None and name not in near:
            continue
        roles = p["역할"].get(role) or [dict(작품=w, 배역=c, 근거=u) for x in [texts.get(name)] if x for w, c, u in zip(x["works"], x["characters"], x["cues"])]
        best = [x for x in p["흥행작"] if not x["특별출연"]]
        genres = [k for k in p["장르"] if genre and genre in k]
        awards = p["연기상"] if award in (None, "", True, "모두") else [x for x in p["연기상"] if award_key(award) in award_key(x["상"])]
        if role and not roles or award and not awards or min_audience and not (best and best[0]["관객"] >= min_audience) or genre and not genres:
            continue
        if gender and not p["성별"] or (age_min or age_max) and not p["나이"]:
            unknown.append(name)
            continue
        if gender and p["성별"] != gender or age_min and p["나이"] < age_min or age_max and p["나이"] > age_max:
            continue
        hits.append(dict(이름=name, 성별=p["성별"] or "미확인", 출생=p["출생"], 나이=p["나이"], 역할=roles, 흥행작=best, 연기상=awards, 장르=genres, 출연작수=len(p["출연작"])))
    key = {"역할 경험": lambda x: (-len(x["역할"]), -x["출연작수"]), "흥행": lambda x: (-(x["흥행작"][0]["관객"] if x["흥행작"] else 0),),
           "수상": lambda x: (-len(x["연기상"]),), "출연작 수": lambda x: (-x["출연작수"],)}[sort]
    hits.sort(key=lambda x: (*key(x), x["이름"]))
    return hits, unknown


def evidence(name, role="", graph="after"):
    """후보 한 사람이 조건에 맞는 까닭이 되는 삼중항."""
    p = profile(name, graph)
    works = {x["작품"] for x in p["역할"].get(role, []) + p["흥행작"]}
    keep = lambda e: e["r"] in ("HAS_GENDER", "IN_AGE_GROUP", "DREW") or e["r"] == "WON_AWARD" or e["r"] == "PLAYED_ROLE" and (not role or e["t"] == role) or e["r"] == "ACTED_IN" and e["t"] in works
    return [e for e in profile(name, graph)["삼중항"] if keep(e)]


def row(x):
    """표에 보일 한 줄."""
    f, a = x["흥행작"][:2], x["연기상"][:2]
    return {"이름": x["이름"], "성별": x["성별"], "나이": x["나이"], "맡은 배역": ", ".join(f"{r['배역']}({short(r['작품'])})" for r in x["역할"][:3]),
            "흥행작": ", ".join(f"{short(h['작품'])} {h['관객'] / 10000:,.0f}만" for h in f), "연기상": f"{len(x['연기상'])}건" + (": " + ", ".join(f"{h['상']} {h['부문']}" for h in a) if a else ""),
            "이 자료의 출연작": x["출연작수"]}


def conditions(q):
    """질문에서 성별·나이대·수상·흥행 조건을 읽는다. 조건이 없으면 빈 dict."""
    c = {}
    if re.search(r"여배우|여자|여성", q):
        c["gender"] = "여성"
    elif re.search(r"남배우|남자|남성", q):
        c["gender"] = "남성"
    ages = [int(x) for x in re.findall(r"([1-9]0)(?=대|\s*[~\-]\s*[1-9]0대|에서 [1-9]0대)", q)]
    if ages:
        c["age_min"], c["age_max"] = min(ages), max(ages) + 9
    if re.search(r"천만 ?(배우|영화|관객)|천만", q):
        c["min_audience"] = 10_000_000
    m = re.search(r"([가-힣]+(?:영화상|종상|예술대상|영화제))[^.?]{0,12}(받|수상|탄)", q)
    if m or re.search(r"(연기상|주연상|조연상|상)[을를]? ?(받|탄)|수상", q):
        c["award"] = m[1] if m else "모두"
    return c


def chemistry(names, graph="after"):
    """후보끼리 함께한 작품. 보드에서 배우 조합을 볼 때 쓴다."""
    g, out = A.graph(graph), []
    for a, b in itertools.combinations(names, 2):
        x = g.relations(a).get((b, "동료"))
        out.append({"배우": a, "상대": b, "함께한 작품": ", ".join(short(w) for w in x["works"]) if x else "없음", "편수": len(x["works"]) if x else 0})
    return sorted(out, key=lambda x: -x["편수"])


def load_board():
    try:
        return json.loads(BOARD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_board(b):
    BOARD.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")


def add_cards(board, part, names):
    cards = board.setdefault(part, [])
    for n in names:
        if n not in [c["이름"] for c in cards]:
            cards.append(dict(이름=n, 단계=STAGES[0], 메모=""))
    return board
