"""충무로 평판조회 LangGraph 에이전트.

질문 읽기 → 그래프 조회 → (근거 없음 | 답 만들기 → 질문지)
질문 읽기·조회·답은 모두 코드로 처리한다. LLM은 근거가 있을 때 질문지를 쓰는 데만 한 번 부른다.
조회 코드는 전후 그래프에 똑같이 쓴다. SUPERVISED·PEER_OF가 없는 그래프에서는 출연·연출을 두 단계 타서 같은 답을 구해 본다.
"""
import collections
import contextvars
import functools
import json
import re
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

import build_graph as B
import llm

ROOT = Path(__file__).parent
TIE_BONUS = {"추천": 0.5, "발탁": 0.5, "사제·선후배": 0.5, "친분": 0.5, "제작진으로 함께함": 0.2, "기타": 0.1}
ROLE_WORDS = {
    "북한 사람": "북한|북측|인민군|탈북|간첩", "경찰·형사": "경찰|형사|순경", "검사·변호사·판사": "검사|변호사|판사|법조인", "의사·간호사": "의사|간호사|의료인",
    "군인": "군인|병사|장교", "왕·왕족·대신": "왕족|임금|왕비|왕자|공주|왕(?![가-힣])", "조직폭력배·범죄자": "조폭|조직폭력|깡패|건달|범죄자|악당|빌런|살인범",
    "기자·방송인": "기자|앵커|아나운서|방송인", "교사·교수": "교사|선생님|교수", "학생": "학생", "종교인·무당": "신부님|신부(?= ?역)|스님|목사|수녀|무당|종교인",
    "회사원·임원": "회사원|직장인|사장|회장|임원", "정치인·공무원": "정치인|국회의원|대통령|공무원", "정보요원·스파이": "스파이|첩보|정보요원|국정원|안기부",
    "예술인·연예인": "예술가|가수|화가|작가|연예인", "요리사·자영업자": "요리사|셰프|자영업", "운전기사·노동자": "운전기사|택시|노동자", "독립운동가": "독립운동|의병",
    "귀신·괴물·초능력자": "귀신|유령|초능력"}
ROLE_ASK = re.compile(r"역할|배역|연기|[가-힣] ?역(을|으로|은|이|의|\s|\?|$)|맡")
SHOW = 15                 # 역할 질문에서 보여 줄 배우 수
# 평판을 누구에게 먼저 물을지 정하는 기준. 화면에서 바꾸며, 접속한 사람마다 따로 적용된다
DEFAULT_CRITERIA = dict(half_life=B.HALF_LIFE, cameo_weight=0.3, max_years=None)
CRITERIA = contextvars.ContextVar("criteria", default=DEFAULT_CRITERIA)
NOTICE = "평판조회는 후보자에게 먼저 알리고 동의를 받은 뒤 진행하세요."


class State(TypedDict, total=False):
    question: str
    graph: str            # before | schema | after
    write: bool           # 질문지까지 만들지
    intent: str           # cast | role | referees | together | path | credit | none
    people: list
    work: str
    cond: dict            # 캐스팅 조건(성별·나이·수상·흥행)
    role: str             # 역할 유형 또는 찾을 배역 말
    rows: list            # 화면에 보일 결과 줄
    triples: list         # 조회한 삼중항
    route: list           # 소개 경로
    answer: str
    sheet: dict
    note: str
    trace: list


class Sheet(BaseModel):
    boss_questions: list[str]
    peer_questions: list[str]


class Graph:
    def __init__(self, name):
        g = json.loads((ROOT / f"data/graph/{name}.json").read_text(encoding="utf-8"))
        self.edges, self.works = g["edges"], g["works"]
        self.computed = any(e["r"] == "SUPERVISED" for e in self.edges)
        self.by = collections.defaultdict(list)
        for e in self.edges:
            self.by[e["h"]].append(e)
            if e["t"] != e["h"]:
                self.by[e["t"]].append(e)
        credit = [e for e in self.edges if e["r"] in ("ACTED_IN", "DIRECTED")]
        self.people = {e["h"] for e in credit}
        self.titles = {e["t"] for e in credit}
        self.cast, self.boss = collections.defaultdict(set), collections.defaultdict(set)
        for e in credit:
            (self.cast if e["r"] == "ACTED_IN" else self.boss)[e["t"]].add(e["h"])
        f = ROOT / "data/role_texts.json"
        self.role_texts = {(x["actor"], x["work"]): x["text"] for x in json.loads(f.read_text(encoding="utf-8"))} if name == "after" and f.exists() else {}
        f = ROOT / "data/status.json"
        self.status = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        f = ROOT / "data/kobis_people.json"
        self.status.update({n: x["생존"] for n, x in json.loads(f.read_text(encoding="utf-8")).items()} if name == "after" and f.exists() else {})

    def credits(self, person, r=None):
        return [e for e in self.by[person] if e["h"] == person and e["r"] in ((r,) if r else ("ACTED_IN", "DIRECTED"))]

    def cameo(self, person, work):
        p = next((e["props"] for e in self.by[person] if e["h"] == person and e["t"] == work and e["r"] == "ACTED_IN"), {})
        return bool(B.CAMEO.search(str(p.get("note", "")) + str(p.get("character", ""))))

    def rescore(self, x, person, who, role):
        """사용자가 정한 기준으로 친밀도를 다시 계산한다. 정한 햇수보다 오래된 작품만 있으면 too_old로 표시한다."""
        c, score, recent = CRITERIA.get(), 0, 0
        for w in x["works"]:
            y = self.works[w]["year"] or B.NOW - 20           # 연도를 모르면 20년 전으로 본다
            if c["max_years"] and B.NOW - y > c["max_years"]:
                continue
            recent += 1
            actors = (person, who) if role == "동료" else (person,) if role == "감독" else (who,)
            score += B.closeness(y, self.works[w]["cast_size"] if role == "동료" else 2, any(self.cameo(a, w) for a in actors), c["half_life"], c["cameo_weight"])
        x.update(score=round(score, 4), too_old=not recent)

    def relations(self, person):
        """person과 함께 일한 사람: {(상대, 구분): {작품, 점수, 삼중항}}. 구분은 person에게 상대가 무엇인지다."""
        out = {}
        if self.computed:
            for e in self.by[person]:
                if e["r"] == "PEER_OF":
                    who, role = (e["t"] if e["h"] == person else e["h"]), "동료"
                elif e["r"] == "SUPERVISED":
                    who, role = (e["h"], "감독") if e["t"] == person else (e["t"], "연출한 배우")
                else:
                    continue
                x = out[(who, role)] = dict(works=e["props"]["works"], score=e["props"]["closeness"], triples=[e])
                if CRITERIA.get() != DEFAULT_CRITERIA:
                    self.rescore(x, person, who, role)
        else:
            for c in self.credits(person):
                acted = c["r"] == "ACTED_IN"
                for who, role in [(p, "동료" if acted else "연출한 배우") for p in self.cast[c["t"]]] + ([(p, "감독") for p in self.boss[c["t"]]] if acted else []):
                    if who == person:
                        continue
                    x = out.setdefault((who, role), dict(works=[], score=0, triples=[]))
                    if c["t"] not in x["works"]:
                        x["works"].append(c["t"])
                        x["score"] += 1
                        x["triples"] += [c] + [e for e in self.credits(who) if e["t"] == c["t"]]
        for e in self.by[person]:
            if e["r"] != "VOUCHED":
                continue
            who = e["t"] if e["h"] == person else e["h"]
            hit = [k for k in out if k[0] == who] or [(who, "인연")]
            for k in hit:
                x = out.setdefault(k, dict(works=[], score=0, triples=[]))
                x["score"] += max(TIE_BONUS[k2] for k2 in e["props"]["kinds"])
                x["triples"].append(e)
                x["quote"] = e["props"]["quotes"][0]
        return out


@functools.lru_cache
def graph(name):
    return Graph(name)


def josa(word, pair):
    """'은는', '이가', '와과' 가운데 받침에 맞는 조사를 붙인다."""
    c = ord(bare(word)[-1]) - 0xAC00
    final = 0 <= c < 11172 and c % 28 > 0
    a, b = {"은는": ("은", "는"), "이가": ("이", "가"), "와과": ("과", "와")}[pair]
    return word + (a if final else b)


def bare(n):
    return re.sub(r"\s*\([^)]*\)$", "", n)


def norm_name(n):
    return re.sub(r"\s", "", n).lower()


# '백두산'에서 배우 '백'을, '이설을 뒤집은'에서 다른 말을 이름으로 읽지 않도록, 두 글자 이하 이름은 뒤에 조사나 호칭이 와야 한다
SHORT = r"(?=(?:은|는|이|가|을|를|의|과|와|랑|이랑|도|만|에게|한테|께|님|씨|배우|감독|이나|나)?(?:[^가-힣]|$))"


def find_names(g, q):
    """질문에서 그래프의 사람 이름을 나온 순서대로 찾는다. 긴 이름을 먼저 맞춘다."""
    hits, taken = [], [False] * len(q)
    forms = collections.defaultdict(list)
    for p in g.people:
        forms[bare(p)].append(p)
    for form in sorted((f for f in forms if f in q), key=len, reverse=True):
        for m in re.finditer(r"(?<![가-힣A-Za-z])" + re.escape(form) + (SHORT if len(form) <= 2 else ""), q):
            if any(taken[m.start():m.end()]):
                continue
            opts = forms[form]
            director = [p for p in opts if "감독" in p]
            around = q[max(0, m.start() - 4):m.end() + 4]
            pick = director[0] if director and "감독" in around else form if form in opts else sorted(opts)[0]
            hits.append((m.start(), pick))
            taken[m.start():m.end()] = [True] * (m.end() - m.start())
    return list(dict.fromkeys(n for _, n in sorted(hits)))


def find_work(g, q):
    m = re.search(r"[《〈<'\"“](.+?)[》〉>'\"”]", q)
    text = m[1] if m else q
    squash = lambda s: re.sub(r"\s", "", s)
    c = [t for t in g.titles if len(squash(bare(t))) >= (1 if m else 3) and (squash(bare(t)) == squash(text) if m else squash(bare(t)) in squash(text))]
    return max(c, key=lambda t: (len(bare(t)), "드라마" not in t, t), default="")


def read_question(s):
    g, q = graph(s["graph"]), s["question"]
    people = find_names(g, q)
    work = find_work(g, re.sub("|".join(map(re.escape, map(bare, people))) or "$^", " ", q))
    bridge = re.search(r"만 (아는|알)|거쳐|통해|닿|소개|이어지|연결|다리", q)
    pairq = bridge or re.search(r"함께|같이|몇 ?편|[와과랑] .*(사이|관계)", q)
    role = ""
    if ROLE_ASK.search(q):
        rest = re.sub("|".join(map(re.escape, map(bare, people))) or "$^", " ", q)
        role = next((k for k, w in ROLE_WORDS.items() if re.search(w, rest)), "")
        if not role:                           # 유형에 없으면 배역 이름·설명에서 그 말을 찾는다(예: 이순신 역)
            m = re.search(r"([가-힣A-Za-z0-9]{2,})\s*(?:역할|배역|역)", rest)
            role = "말:" + m[1] if m and m[1] not in ("어떤", "무슨", "주요") else ""
    import casting
    cond = casting.conditions(q) if not people and not re.search(r"누가 (감독|연출)", q) else {}
    if cond:
        intent = "cast"
    elif role:
        intent = "role"
    elif len(people) == 1 and re.search(r"(나온|출연한|찍은|연출한|만든) (드라마|영화|작품)|출연작|필모", q):
        intent = "unsupported"                 # 출연작 목록은 이 에이전트의 일이 아니다. 엉뚱한 평판 답을 주지 않는다
    elif len(people) == 1 and re.search(r"가장|제일|많이|누구", q):
        intent = "referees"
    elif len(people) >= 2:
        intent = "path" if bridge else "together"
    elif len(people) == 1 and work and re.search(r"연출|감독했|만들|출연|나왔|나오", q):
        intent = "credit"
    elif len(people) == 1 and pairq and re.search(r"[와과랑]\s", q) and not re.search(r"(함께|같이) ?(일한|한|작업한|나온|출연한|찍은)? ?(감독|배우|동료|사람)", q):
        intent = "none"                        # 두 번째 사람을 그래프에서 못 찾음. 한 사람 질문으로 바꿔 답하지 않는다
    else:
        intent = "referees" if people else "none"
    return dict(people=people[:2], work=work, role=role, cond=cond, intent=intent, trace=[f"질문 읽기: {intent}, 사람 {people[:2]}, 작품 {work or '없음'}" + (f", 역할 {role}" if role else "")])


def row(g, who, role, x):
    return dict(이름=who, 관계=role, 편수=len(x["works"]), 작품=x["works"], 점수=round(x["score"], 2), 생존=g.status.get(who, "미확인"), 원문근거=x.get("quote", ""))


def slim(es):
    out = {}
    for e in es:
        out[(e["h"], e["r"], e["t"])] = {k: e[k] for k in ("h", "h_type", "r", "t", "t_type", "props", "sources")}
    return list(out.values())


def best_path(g, a, b):
    """가장 짧은 소개 경로. 길이가 같으면 가장 약한 고리의 점수가 큰 쪽을 고른다. 사망한 사람은 거치지 않는다."""
    layer, seen = {a: (float("inf"), [a], [])}, {a}
    for _ in range(4):
        nxt = {}
        for p, (low, names, steps) in layer.items():
            best = {}
            for (who, role), x in g.relations(p).items():
                if who not in best or x["score"] > best[who][1]["score"]:
                    best[who] = (role, x)
            for who, (role, x) in best.items():
                if who in seen or (who != b and "사망" in g.status.get(who, "")):
                    continue
                cand = (min(low, x["score"]), names + [who], steps + [(role, x)])
                if who not in nxt or cand[0] > nxt[who][0]:
                    nxt[who] = cand
        if b in nxt:
            return nxt[b]
        seen |= set(nxt)
        layer = nxt
    return None


def who_played(g, role):
    """그 역할을 맡은 배우: {배우: {작품, 배역, 근거, 삼중항}}. 역할 유형이 없는 그래프는 배역 속성의 글자를 찾는다."""
    out = {}
    typed = [e for e in g.edges if e["r"] == "PLAYED_ROLE" and e["t"] == role]
    if typed:
        for e in typed:
            p = e["props"]
            out[e["h"]] = dict(works=p["works"], characters=p["characters"], cues=p["cues"], triples=[e])
        return out
    word = re.escape(role[2:]) if role.startswith("말:") else ROLE_WORDS[role]
    texts = g.role_texts if role.startswith("말:") else {}
    hits = []
    for e in g.edges:
        if e["r"] == "ACTED_IN":
            text = texts.get((e["h"], e["t"])) or e["props"].get("character", "")
            if m := re.search(word, text):
                own = re.search(word + r"(?!의|에게|을|를|과|와|\s*(?:모|부|처|아들|딸|아내|부인)\b)", e["props"].get("character", "") or "") or re.search(word + r"\s*(\([^)]*\))?\s*역", text)
                hits.append((e, text, m, bool(own)))
    # 배역 이름이 맞는 사람이 있으면 설명에만 그 말이 나오는 사람은 뺀다('이순신에게 투항한 준사'는 이순신 역이 아니다)
    named = any(own for *_, own in hits) if role.startswith("말:") else False
    for e, text, m, own in hits:
        if own or not named:
            x = out.setdefault(e["h"], dict(works=[], characters=[], cues=[], triples=[]))
            x["works"].append(e["t"])
            x["characters"].append(e["props"].get("character", "") or text[:20])
            x["cues"].append(m[0])
            x["triples"].append(e)
    return out


def first_referee(g, person, role):
    c = [(x["score"], who, x) for (who, r), x in g.relations(person).items() if r == role and "사망" not in g.status.get(who, "") and not x.get("too_old")]
    return max(c, key=lambda z: (z[0], z[1]), default=None)


def look_up_role(g, s):
    found, ps = who_played(g, s["role"]), s["people"]
    if ps and re.search(r"중에|가운데|배우 중|아는|물어|함께|같이", s["question"]):
        near = {who for who, _ in g.relations(ps[0])}      # 이 사람과 함께 일한 배우로 좁힌다
        found = {a: x for a, x in found.items() if a in near}
    elif ps:
        found = {a: x for a, x in found.items() if a == ps[0]}
    order = sorted(found.items(), key=lambda z: ("사망" in g.status.get(z[0], ""), -len(z[1]["works"]), -len(g.by[z[0]]), z[0]))
    rows, es = [], []
    for a, x in order[:SHOW]:
        boss, peer = first_referee(g, a, "감독"), first_referee(g, a, "동료")
        rows.append({"이름": a, "배역": x["characters"], "작품": x["works"], "역할 근거": x["cues"], "생존": g.status.get(a, "미확인"),
                     "물어볼 감독": boss[1] if boss else "없음", "물어볼 동료": peer[1] if peer else "없음"})
        es += x["triples"] + [e for z in (boss, peer) if z for e in z[2]["triples"]]
    return rows, es, len(found)


def look_up(s):
    g, ps, it = graph(s["graph"]), s["people"], s["intent"]
    rows, es, route = [], [], []
    if it == "referees":
        rel = g.relations(ps[0])
        q = re.sub(bare(ps[0]) + r"\s*감독", "", s["question"])
        want = [r for r in ("감독", "동료") if r in q] or (["연출한 배우"] if "배우" in q and g.credits(ps[0], "DIRECTED") else [])
        if re.search(r"발탁|추천한|추천해 ?준", q):   # 원문에 적힌 인연을 직접 물으면 그 기록만 본다
            rel = {k: x for k, x in rel.items() if x.get("quote")}
        by = (lambda x: len(x["works"])) if re.search(r"많이|최다", q) else (lambda x: x["score"])
        ranked = sorted(((k, x) for k, x in rel.items() if (not want or k[1] in want)), key=lambda z: (-by(z[1]), -z[1]["score"], z[0][0]))
        ranked = [z for z in ranked if "사망" not in g.status.get(z[0][0], "") and not z[1].get("too_old")]
        if len(want) == 1:
            top = ranked[:5]
        else:                                   # 감독과 동료를 같은 비중으로 보여 준다
            top = [z for z in ranked if z[0][1] == "감독"][:3] + [z for z in ranked if z[0][1] != "감독"][:3]
        rows, es = [row(g, *k, x) for k, x in top], [e for _, x in top for e in x["triples"]]
    elif it == "together":
        hit = [(k, x) for k, x in g.relations(ps[0]).items() if k[0] == ps[1]]
        if "드라마" in s["question"]:
            hit = [(k, {**x, "works": [w for w in x["works"] if "드라마" in w]}) for k, x in hit]
            hit = [z for z in hit if z[1]["works"]]
        rows, es = [row(g, *k, x) for k, x in hit], [e for _, x in hit for e in x["triples"]]
    elif it == "path":
        p = best_path(g, *ps)
        if p:
            route = p[1]
            rows = [{**row(g, n, role, x), "구간": f"{a} → {n}"} for a, n, (role, x) in zip(route, route[1:], p[2])]
            es = [e for _, x in p[2] for e in x["triples"]]
    elif it == "credit":
        want = "DIRECTED" if re.search(r"연출|감독했|만들", s["question"]) else "ACTED_IN"
        es = [e for e in g.credits(ps[0], want) if e["t"] == s["work"]]
        rows = [dict(이름=ps[0], 관계=want, 작품=[s["work"]])] if es else []
    elif it == "cast":
        import casting
        hits, unknown = casting.search(role=s["role"].removeprefix("말:"), graph=s["graph"], **s["cond"])
        rows = [casting.row(x) for x in hits[:SHOW]]
        es = [e for x in hits[:SHOW] for e in casting.evidence(x["이름"], s["role"].removeprefix("말:"), s["graph"])]
        if rows:
            rows[0].update(전체=len(hits), 미확인=len(unknown))
        s = {**s, "trace": s["trace"] + [f"조건 {s['cond']} 조회: {len(hits)}명, 성별·나이를 몰라 제외 {len(unknown)}명"]}
    elif it == "role":
        rows, es, total = look_up_role(g, s)
        s = {**s, "trace": s["trace"] + [f"역할 조회: 모두 {total}명"]}
        if total > len(rows):
            rows[0]["전체"] = total
    es = slim(es)
    return dict(rows=rows, triples=es, route=route, trace=s["trace"] + [f"그래프 조회({s['graph']}): 결과 {len(rows)}줄, 삼중항 {len(es)}개"])


def has_evidence(s):
    return "make_answer" if s["rows"] else "no_evidence"


def no_evidence(s):
    ps, g = s.get("people", []), graph(s["graph"])
    if s["intent"] == "unsupported":
        text = f"이 에이전트는 평판조회 대상과 인연을 찾습니다. {bare(ps[0])}의 출연작 목록은 답하지 않습니다. “{bare(ps[0])}의 평판은 누구에게 묻나요?”처럼 물어봐 주세요."
    elif s["intent"] == "cast":
        text = "근거가 없습니다. 이 그래프에서 조건에 모두 맞는 배우를 찾지 못했습니다."
    elif s["intent"] == "role":
        what = s["role"].removeprefix("말:")
        text = f"근거가 없습니다. 이 자료의 배역 설명에서 " + (f"{josa(ps[0], '와과')} 관련해 " if ps else "") + f"'{what}' 역할 기록을 찾지 못했습니다."
    elif s["intent"] == "credit":
        others = sorted(g.boss[s["work"]] if re.search(r"연출|감독했|만들", s["question"]) else [])
        text = f"아니요. 이 자료에는 {ps[0]}의 해당 기록이 없습니다." + (f" 《{bare(s['work'])}》의 감독은 {', '.join(others)}입니다." if others else "")
    elif s["intent"] == "together":
        text = f"근거가 없습니다. 이 자료 안에서 {josa(ps[0], '와과')} {josa(ps[1], '이가')} 함께 일한 기록을 찾지 못했습니다."
    elif s["intent"] == "path":
        text = f"근거가 없습니다. {ps[0]}에서 {ps[1]}까지 이어지는 길을 찾지 못했습니다."
    elif ps:
        text = "근거가 없습니다. 질문에 나온 사람 가운데 이 자료에서 찾지 못한 사람이 있거나 함께 일한 기록이 없습니다."
    else:
        text = "근거가 없습니다. 질문에 나온 사람을 이 자료에서 찾지 못했습니다."
    return dict(answer=text, sheet={}, trace=s["trace"] + ["근거 없음: LLM을 부르지 않음"])


def make_answer(s):
    ps, rows = s["people"], s["rows"]
    works = lambda r: ", ".join(r["작품"][:4]) + (" 등" if len(r["작품"]) > 4 else "")
    if s["intent"] == "cast":
        text = f"이 자료에서 조건에 맞는 배우는 {rows[0]['전체']}명입니다: {', '.join(r['이름'] for r in rows[:8])}" + (" 등." if rows[0]["전체"] > 8 else ".")
        if rows[0]["미확인"]:
            text += f" 성별이나 나이를 확인하지 못한 {rows[0]['미확인']}명은 뺐습니다."
    elif s["intent"] == "role":
        what, total = s["role"].removeprefix("말:"), rows[0].get("전체", len(rows))
        names = ", ".join(f"{r['이름']}({r['배역'][0]}, {bare(r['작품'][0])})" for r in rows[:5])
        text = f"'{what}' 역할을 맡은 배우는 {total}명입니다: {names}" + (" 등." if total > 5 else ".") + " 배우마다 평판을 물어볼 감독과 동료를 함께 찾았습니다."
    elif s["intent"] == "referees":
        parts = []
        for role in ("감독", "동료"):
            r = next((r for r in rows if r["관계"] == role), None)
            if r:
                parts.append(f"{josa(role, '은는')} {r['이름']}({r['편수']}편: {works(r)})")
        if re.search(r"발탁|추천한|추천해 ?준", s["question"]):
            text = f"원문에 {bare(ps[0])}의 발탁·추천 인연이 적힌 사람은 " + ", ".join(r["이름"] for r in rows) + "입니다."
        elif parts:
            text = f"{ps[0]}의 평판을 먼저 물을 " + ", ".join(parts) + "입니다."
        else:
            lead = {"연출한 배우": f"{josa(ps[0], '이가')} 연출한 배우 가운데 가장 가깝게 일한 사람은"}.get(rows[0]["관계"], f"{josa(ps[0], '와과')} 인연이 있는 사람은")
            text = f"{lead} {rows[0]['이름']}({rows[0]['편수']}편: {works(rows[0])})입니다."
    elif s["intent"] == "together":
        text = f"{ps[0]}에게 {josa(ps[1], '은는')} " + " / ".join(f"{r['관계']}, {r['편수']}편({works(r)})" if r["작품"] else f"{r['관계']}" for r in rows) + "입니다."
    elif s["intent"] == "path":
        text = " → ".join(s["route"]) + f" 순서로 닿습니다. 소개는 {len(s['route']) - 2}명을 거칩니다."
    else:
        text = f"네. {ps[0]}의 《{s['work']}》 {'연출' if rows[0]['관계'] == 'DIRECTED' else '출연'} 기록이 있습니다."
    if s["intent"] == "together":
        gone = [f"{p}({graph(s['graph']).status[p]})" for p in ps if "사망" in graph(s["graph"]).status.get(p, "")]
        if gone:
            text += f" 다만 {', '.join(gone)}으로 기록되어 있어 평판을 물을 수 없습니다."
    quotes = [r["원문근거"] for r in rows if r.get("원문근거")]
    if quotes and s["intent"] != "credit":
        text += f" 원문 근거: “{quotes[0]}”"
    return dict(answer=text, trace=s["trace"] + ["답 만들기: 조회 결과로만 작성"])


DEFAULT_SHEET = dict(boss_questions=["현장에서 맡긴 일을 어느 정도까지 스스로 해냈나요?", "의견이 달랐을 때 어떻게 풀어 갔나요?", "다시 함께 일할 기회가 있다면 어떤 역할을 맡기고 싶나요?"],
                     peer_questions=["함께 일할 때 준비와 약속을 어떻게 지켰나요?", "현장 분위기가 어려울 때 어떤 모습을 보였나요?", "함께 일하며 도움이 필요해 보였던 점은 무엇이었나요?"])
SHEET_SYSTEM = """영화·드라마 캐스팅 담당자가 평판조회 때 쓸 질문을 만든다.
- 감독에게 묻는 질문 3개, 동료 배우에게 묻는 질문 3개를 한국어 존댓말로 쓴다. 한 질문은 60자 안팎이다.
- 주어진 작품을 함께했다는 사실만 쓴다. 성격, 소문, 사건, 평가를 사실처럼 쓰지 않는다.
- 예·아니요로 끝나지 않게, 실제 있었던 행동을 묻는다.
- 나이, 결혼·임신, 가족, 건강, 종교, 정치 성향, 외모는 묻지 않는다."""
BANNED = re.compile(r"결혼|임신|이혼|자녀|종교|정치|건강|질병|외모|몸매|나이|연애")


def write_sheet(s):
    if not s.get("write") or s["intent"] != "referees":
        return dict(sheet={}, trace=s["trace"])
    facts = "\n".join(f"- {r['이름']} ({r['관계']}): {', '.join(r['작품'][:3])}" for r in s["rows"] if r["작품"])
    note = f"{llm.MODEL}이 작성"
    try:
        sheet = llm.parse("sheet", SHEET_SYSTEM, f"후보: {s['people'][0]}\n함께 일한 사람:\n{facts}", Sheet)
        allqs = sheet["boss_questions"] + sheet["peer_questions"]
        known = {bare(w) for r in s["rows"] for w in r["작품"]}
        titles = {bare(t) for q in allqs for t in re.findall(r"[《〈](.+?)[》〉]", q)}
        if not titles <= known or any(BANNED.search(re.sub(r"[《〈].+?[》〉]", "", q)) for q in allqs) or not all(sheet.values()):
            sheet, note = DEFAULT_SHEET, "모델 답이 검사를 통과하지 못해 기본 질문을 씀"
    except Exception as e:
        sheet, note = DEFAULT_SHEET, f"모델을 쓰지 못해 기본 질문을 씀({type(e).__name__})"
    return dict(sheet=sheet, note=note, trace=s["trace"] + [f"질문지: {note}"])


def build():
    b = StateGraph(State)
    for f in (read_question, look_up, no_evidence, make_answer, write_sheet):
        b.add_node(f.__name__, f)
    b.add_edge(START, "read_question")
    b.add_edge("read_question", "look_up")
    b.add_conditional_edges("look_up", has_evidence, ["make_answer", "no_evidence"])
    b.add_edge("make_answer", "write_sheet")
    b.add_edge("write_sheet", END)
    b.add_edge("no_evidence", END)
    return b.compile()


app = build()


def ask(question, graph_name="after", write=False):
    return app.invoke(dict(question=question, graph=graph_name, write=write))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    r = ask(" ".join(sys.argv[1:]) or "황정민의 평판은 누구에게 물어야 하나요?", write=True)
    print(r["answer"], *r["trace"], json.dumps(r["sheet"], ensure_ascii=False, indent=1), sep="\n")
