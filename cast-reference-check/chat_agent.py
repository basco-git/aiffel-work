"""대화형 캐스팅 에이전트 (LangGraph).

think(LLM이 도구를 고름) ⇄ act(그래프 조회 도구 실행) → check(답에 나온 이름이 조회 결과에 있는지 검사)
앞선 대화를 이어받으므로 "북한 사람 역할 한 배우는?" 다음에 "그럼 송강호는 누구에게 물어봐?"라고 물을 수 있다.
"""
import json
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import agent as A
import casting as C
import llm

MAX_STEPS = 6
REL = {"출연": "ACTED_IN", "연출": "DIRECTED", "수상": "WON_AWARD", "장르": "HAS_GENRE", "주제": "HAS_THEME", "배경장소": "SET_IN",
       "제작배급": "PRODUCED_OR_DISTRIBUTED_BY", "맡은역할": "PLAYED_ROLE", "추천발탁": "VOUCHED", "흥행": "DREW", "감독과배우": "SUPERVISED", "동료": "PEER_OF"}
SYSTEM = f"""너는 캐스팅 담당자를 돕는 에이전트다. 한국 영화·드라마 그래프를 도구로 조회해, 후보 배우를 찾고 그 배우의 평판을 누구에게 물어볼지 알려 준다.
- 사실은 반드시 도구로 조회한다. 네가 알고 있는 영화 지식으로 채우지 않는다. 도구 결과에 없으면 "이 자료에서 찾지 못했습니다"라고 쓴다.
- 성별·나이·수상·흥행·장르 조건이 하나라도 있으면 find_candidates 하나로 모든 조건을 한 번에 조회한다. 여러 번 나눠 조회해 맞추지 않는다. 한 배우의 정보는 actor_profile을 쓴다.
- 역할 조건만 있으면 find_role_actors를 쓴다. 그 결과에 배우별 물어볼 감독·동료가 들어 있으니 함께 알려 준다.
- 역할 배우를 답할 때는 전체_배우_수를 먼저 밝힌다. 일부만 적으면 "이 가운데"라고 쓰고 나머지가 있음을 알린다. 임의로 줄이고 전부인 것처럼 쓰지 않는다.
- 사용자가 물은 역할이 유형보다 좁으면(예: 의사와 '의사·간호사') 사람을 임의로 빼지 말고 유형 이름과 전체 수를 그대로 밝히고, 배역 근거를 함께 적는다.
- 나이는 올해에서 출생 연도를 뺀 값이다. 성별·나이 미확인으로 빠진 사람이 있으면 알린다. 관객 수는 작품 성적이며 배우 한 사람의 성과로 말하지 않는다.
- "A에게 B의 평판을 물어도 되나"처럼 두 사람이 나오면 common_works로 관계와 사망 기록을 확인한다. 사망 기록이 있으면 먼저 알린다.
- find_referees 결과는 친밀도 순이다. 작품 수 순이라고 쓰지 않는다.
- 작품의 관객 수·매출액은 그 작품을 explore의 '흥행'으로, 어떤 작품에서 맡은 배역 이름은 그 작품을 explore의 '출연'으로 찾는다. 감독의 연출작이나 배우의 출연작을 explore로 보면 작품마다 관객 수가 함께 나오니 따로 조회하지 않는다.
- 질문의 전제(감독, 출연 여부 등)가 조회 결과와 다르면 먼저 바로잡고 답한다.
- 찾지 못한 것을 네가 아는 이름으로 적지 않는다. "○○ 역을 확인하지 못했다"처럼 쓰지 말고 "배역을 찾지 못했다"고 쓴다.
- 특정 배우의 평판을 물을 사람은 find_referees, 두 사람의 공동 작품은 common_works, 소개 경로는 intro_path, 그 밖의 수상·장르·출연작 등은 explore를 쓴다.
- '그 배우', '그럼' 같은 말은 앞선 대화에서 찾아 이어 간다.
- 연기력, 존재감, 이미지 같은 평가는 자료에 없으니 쓰지 않는다. 기록만 정리한다.
- 실제 평판, 성격, 소문, 친분의 깊이는 자료에 없다. 지어내지 말고 누구에게 왜 물을지만 답한다.
- 사망 기록이 있는 사람에게는 물으라고 하지 않는다.
- 자료는 과제에서 받은 영화, 2004년 이후 관객 100만 명을 넘은 한국 영화, 주요 배우 10명의 드라마다. '모두'라고 단정하지 말고 '이 자료에서는'이라고 쓴다.
- 답은 한국어 존댓말로 짧게 쓴다. 결론을 먼저 쓰고 근거 작품은 《》로 적는다. 사람이 여럿이면 목록으로 최대 10명까지 쓴다.
- 캐스팅이나 이 자료와 관계없는 질문에는 할 수 있는 일을 한 문장으로 안내한다."""


def tool(name, desc, props, required):
    return dict(type="function", name=name, description=desc, strict=False,
                parameters=dict(type="object", properties=props, required=required, additionalProperties=False))


S = lambda d, **k: dict(type="string", description=d, **k)
TOOLS = [
    tool("find_role_actors", "어떤 역할(신분·직업·배역 이름)을 맡은 배우를 찾는다. 배우마다 평판을 물어볼 감독과 동료도 준다.",
         dict(role=S(f"역할 유형 {', '.join(A.ROLE_WORDS)} 가운데 하나. 없으면 배역 설명에서 찾을 짧은 낱말(예: 이순신, 치킨)"),
              works_with=S("이 사람과 함께 일한 배우로 좁힐 때의 이름")), ["role"]),
    tool("find_candidates", "캐스팅 조건을 모두 만족하는 배우를 찾는다. 필요한 조건만 넣는다.",
         dict(role=S(f"역할 유형 {', '.join(A.ROLE_WORDS)} 가운데 하나, 또는 배역 설명에서 찾을 낱말"), gender=S("성별", enum=["여성", "남성"]),
              age_min=dict(type="integer", description="최소 나이"), age_max=dict(type="integer", description="최대 나이"),
              award=S("상 이름(예: 청룡영화상). 어떤 연기상이든 괜찮으면 '모두'"), min_audience=dict(type="integer", description="이 관객 수 이상인 영화에 출연(천만이면 10000000)"),
              genre=S("출연한 작품의 장르(예: 스릴러)"), works_with=S("이 사람과 함께 일한 배우로 좁힘"), sort=S("정렬", enum=C.SORTS)), []),
    tool("actor_profile", "배우 한 사람의 성별, 나이, 맡은 역할, 흥행작, 연기상, 장르를 본다.", dict(person=S("이름")), ["person"]),
    tool("find_referees", "한 사람의 평판을 물어볼 감독과 동료를 친밀도 순으로 찾는다.", dict(person=S("이름"), kind=S("종류", enum=["감독", "동료", "모두"])), ["person"]),
    tool("common_works", "두 사람이 함께한 작품과 관계를 찾는다.", dict(a=S("이름"), b=S("이름")), ["a", "b"]),
    tool("intro_path", "a가 b에게 닿는 가장 짧은 소개 경로를 찾는다.", dict(a=S("아는 사람"), b=S("닿고 싶은 사람")), ["a", "b"]),
    tool("explore", "사람·작품·상·장르·장소·회사 등 아무 노드의 이어진 관계를 본다.", dict(name=S("노드 이름"), relation=S("관계", enum=list(REL))), ["name"]),
    tool("write_questions", "한 배우의 평판조회 질문지(감독용·동료용)를 만든다. 사용자가 질문지를 원할 때만 쓴다.", dict(person=S("이름")), ["person"]),
]


class State(TypedDict, total=False):
    question: str
    history: list       # [{role, content}] 앞선 대화
    items: list         # 이번 질문에서 모델과 주고받은 것
    calls: list
    steps: list         # 화면에 보일 도구 사용 기록
    triples: list
    evidence: str       # 도구 결과 전체. 답 검사에 쓴다
    answer: str
    retried: bool
    note: str


def person(g, name):
    """'이병헌 감독'처럼 불러도 그래프의 이름으로 바꾼다."""
    if name in g.people:
        return name
    got = A.find_names(g, name)
    return got[0] if got else None


def run_tool(name, a):
    g = A.graph("after")
    base = dict(graph="after", trace=[], question="", people=[], work="", role="")
    for k in ("person", "a", "b", "works_with"):
        if a.get(k):
            p = person(g, a[k])
            if not p:
                return dict(결과="없음", 이유=f"'{a[k]}'을(를) 이 자료에서 찾지 못함"), []
            a = {**a, k: p}
    if name == "find_candidates":
        keys = ("gender", "age_min", "age_max", "award", "min_audience", "genre", "works_with", "sort")
        role = a.get("role") or ""
        role = role if role in A.ROLE_WORDS else next((k for k, w in A.ROLE_WORDS.items() if role and re.search(w, role)), role)
        hits, unknown = C.search(role=role, **{k: a[k] for k in keys if a.get(k)})
        used = {k: a[k] for k in keys if a.get(k) and k != "sort"}
        loose = {} if hits else {k: len(C.search(role=role, **{x: v for x, v in used.items() if x != k})[0]) for k in used}
        return dict(적용한_조건={k: v for k, v in a.items() if v}, **({"조건_하나를_풀면": loose, "알릴_것": "조건을 만족하는 배우가 없다. 조건을 하나 풀었을 때의 인원도 함께 알린다"} if loose else {}), 안내="아래 배우는 조건을 모두 만족한다. 다시 거르지 않는다", 전체_배우_수=len(hits), 배우=[C.row(x) for x in hits[:12]], 성별나이_미확인으로_제외=len(unknown)), A.slim([e for x in hits[:12] for e in C.evidence(x["이름"], role)])
    if name == "actor_profile":
        p = C.profile(a["person"])
        return dict(이름=p["이름"], 성별=p["성별"], 출생=p["출생"], 올해_나이=p["나이"], 생존=p["생존"], 역할={k: v[:4] for k, v in p["역할"].items()}, 흥행작=p["흥행작"][:5],
                    연기상_수=len(p["연기상"]), 연기상=p["연기상"][:12], 장르={k: len(v) for k, v in p["장르"].items()}, 이_자료의_출연작_수=len(p["출연작"])), A.slim(C.evidence(a["person"]))
    if name == "find_role_actors":
        role = a["role"] if a["role"] in A.ROLE_WORDS else next((k for k, w in A.ROLE_WORDS.items() if re.search(w, a["role"])), "말:" + a["role"])
        s = {**base, "role": role, "people": [a["works_with"]] if a.get("works_with") else [], "question": "함께"}
        rows, es, total = A.look_up_role(g, s)
        if s["people"]:
            rel = g.relations(s["people"][0])
            for row in rows:
                row["함께한 작품"] = sorted({w for (who, _), x in rel.items() if who == row["이름"] for w in x["works"]})
                row.pop("물어볼 동료", None)
        note = f"아래 배우는 모두 {s['people'][0]}와(과) 함께 일한 사람이다. 다시 거르지 않는다" if s["people"] else "역할만으로 찾음"
        return dict(역할=role.removeprefix("말:"), 적용한_조건=note, 전체_배우_수=total, 배우=rows), A.slim(es)
    if name == "explore":
        found = [n for n in g.by if A.norm_name(n) == A.norm_name(a["name"])] or [n for n in g.by if A.norm_name(A.bare(n)) == A.norm_name(a["name"])] \
            or [n for n in g.by if A.norm_name(a["name"]) in A.norm_name(n)]
        if not found:
            return dict(결과="없음", 이유=f"'{a['name']}'을(를) 이 자료에서 찾지 못함"), []
        n = max(found, key=lambda x: len(g.by[x]))
        es = [e for e in g.by[n] if not a.get("relation") or e["r"] == REL.get(a["relation"])]
        count = {}
        for e in es:
            count[e["r"]] = count.get(e["r"], 0) + 1
        if not a.get("relation"):                # 종류마다 몇 개씩만 보여 개수를 줄인다
            seen, part = {}, []
            for e in es:
                seen[e["r"]] = seen.get(e["r"], 0) + 1
                if seen[e["r"]] <= 5:
                    part.append(e)
            es = part
        es = es[:40]
        keep = ("character", "year", "category", "work", "count", "characters", "audience", "sales", "birth_year")
        audience = {e["t"]: x["props"]["audience"] for e in es if e["r"] in ("ACTED_IN", "DIRECTED") for x in g.by[e["t"]] if x["r"] == "DREW"} if n in g.people else {}
        about = {k: [x["h"] if k == "감독" else x["t"] for x in g.by[n] if x["r"] == r] for k, r in (("감독", "DIRECTED"), ("제작배급", "PRODUCED_OR_DISTRIBUTED_BY"))} if n in g.titles else {}
        return dict(노드=n, **({"작품별_관객수": dict(sorted(audience.items(), key=lambda z: -z[1]))} if audience else {}), **({"작품_정보": about} if about else {}), 비슷한_이름=[x for x in found if x != n][:5], 관계별_개수=count,
                    관계=[[e["h"], e["r"], e["t"], {k: e["props"][k] for k in keep if e["props"].get(k)}] for e in es]), A.slim(es)
    if name == "write_questions":
        s = {**base, "intent": "referees", "people": [a["person"]], "question": "", "write": True}
        s.update(A.look_up(s))
        if not s["rows"]:
            return dict(결과="없음"), []
        r = A.write_sheet(s)
        return dict(배우=a["person"], 물을_사람=[(x["이름"], x["관계"]) for x in s["rows"]], 질문지=r["sheet"], 안내=A.NOTICE), s["triples"]
    if name == "find_referees":
        s = {**base, "intent": "referees", "people": [a["person"]], "question": a.get("kind", "") if a.get("kind") != "모두" else ""}
    else:
        s = {**base, "intent": "together" if name == "common_works" else "path", "people": [a["a"], a["b"]]}
    r = A.look_up(s)
    dead = {p: g.status[p] for p in s["people"] if "사망" in g.status.get(p, "")}
    return dict(결과=r["rows"] or "없음", 경로=r["route"], 사망_기록=dead), r["triples"]


def think(s):
    items = s.get("items") or [*s.get("history", [])[-8:], dict(role="user", content=s["question"])]
    last = len(s.get("steps", [])) >= MAX_STEPS
    r = llm.respond("chat", SYSTEM, items, [] if last else TOOLS)
    items = items + [dict(type="function_call", **c) for c in r["calls"]]
    return dict(items=items, calls=r["calls"], answer=r["text"])


def act(s):
    items, steps, triples, ev = list(s["items"]), list(s.get("steps", [])), list(s.get("triples", [])), s.get("evidence", "")
    for c in s["calls"]:
        try:
            args = json.loads(c["arguments"])
            # 역할 말고도 성별·나이·수상·흥행 조건이 있으면 역할만으로 찾지 않는다. 결과가 많으면 모델이 일부만 보고 답하기 때문이다
            if c["name"] == "find_role_actors" and (cond := C.conditions(s["question"])):
                c, args = {**c, "name": "find_candidates"}, {**args, **cond}
            out, es = run_tool(c["name"], args)
        except Exception as e:
            args, out, es = c["arguments"], dict(결과="오류", 이유=type(e).__name__), []
        text = json.dumps(out, ensure_ascii=False)
        items.append(dict(type="function_call_output", call_id=c["call_id"], output=text))
        steps.append(dict(도구=c["name"], 입력=args, 삼중항=len(es)))
        triples += es
        ev += text
    return dict(items=items, steps=steps, triples=A.slim(triples), evidence=ev, calls=[])


def unsupported(s):
    """답에 나온 사람·작품 가운데 조회 결과에도 대화에도 없는 것."""
    g = A.graph("after")
    ground = A.norm_name(s.get("evidence", "") + s["question"] + "".join(h["content"] for h in s.get("history", [])))
    names = {A.bare(n) for n in A.find_names(g, s["answer"])} | {A.bare(w) for w in re.findall(r"《(.+?)》", s["answer"])}
    leak = ["도구 호출 문구"] if re.search(r'\{\s*"\w+"\s*:', s["answer"]) else []      # 답에 섞인 조회 명령
    return leak + sorted(n for n in names if A.norm_name(n) not in ground)


def wrong_count(s):
    """도구가 센 전체 배우 수를 답이 빠뜨렸거나 다르게 말했으면 맞는 수를 돌려준다. 도구를 한 번만 썼을 때만 본다."""
    totals = re.findall(r'"전체_배우_수": (\d+)', s.get("evidence", ""))
    said = re.findall(r"(\d+)\s*명", s["answer"].replace("*", ""))
    return totals[0] if len(totals) == 1 and totals[0] != "0" and totals[0] not in said else None


def check(s):
    bad, count = unsupported(s), wrong_count(s)
    if not bad and count and s.get("retried"):
        return dict(answer=f"{s['answer']}\n\n(조회 결과는 모두 {count}명입니다. 위에는 일부만 적혀 있을 수 있습니다.)", note="인원수를 코드로 바로잡음", calls=[])
    if not bad and count:
        msg = f"조회한 전체 배우는 {count}명이다. 이 수를 밝히고, 일부만 적었으면 그렇다고 알려라. 앞선 초안은 언급하지 말고 완성된 답만 다시 써라."
        return dict(items=s["items"] + [dict(role="assistant", content=s["answer"]), dict(role="user", content=msg)], retried=True, note="다시 답하게 함")
    if not bad:
        return dict(note="이름과 인원수가 조회 결과와 맞음", calls=[])
    if s.get("retried"):
        return dict(answer="조회 결과로 확인되지 않는 이름이 답에 섞여 답을 내지 않았습니다. 질문을 조금 바꿔 주세요.", note=f"검사에서 막음: {', '.join(bad)}", calls=[])
    msg = f"조회 결과에 없는 이름이 답에 있다: {', '.join(bad)}. 도구로 확인하거나 빼고, 앞선 초안은 언급하지 말고 완성된 답만 다시 써라."
    return dict(items=s["items"] + [dict(role="assistant", content=s["answer"]), dict(role="user", content=msg)], retried=True, note="다시 답하게 함")


def build():
    b = StateGraph(State)
    for f in (think, act, check):
        b.add_node(f.__name__, f)
    b.add_edge(START, "think")
    b.add_conditional_edges("think", lambda s: "act" if s["calls"] else "check", ["act", "check"])
    b.add_edge("act", "think")
    b.add_conditional_edges("check", lambda s: "think" if s["note"] == "다시 답하게 함" else END, ["think", END])
    return b.compile()


app = build()


def chat(question, history=()):
    """답과 도구 기록을 돌려준다. 모델을 쓸 수 없으면 규칙으로 읽는 무료 조회로 대신한다."""
    try:
        return app.invoke(dict(question=question, history=list(history)), dict(recursion_limit=30))
    except Exception as e:
        r = A.ask(question)
        return dict(answer=r["answer"], steps=[], triples=r["triples"], note=f"모델을 쓰지 못해 무료 조회로 답함({type(e).__name__}: {str(e)[:80]})")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    hist = []
    for q in sys.argv[1:]:
        before = llm.spent()
        r = chat(q, hist)
        print(f"\n질문: {q}\n답: {r['answer']}\n도구: {[(x['도구'], x['입력']) for x in r.get('steps', [])]}\n검사: {r['note']} · ${llm.spent() - before:.4f}")
        hist += [dict(role="user", content=q), dict(role="assistant", content=r["answer"])]
    print(f"누적 ${llm.spent():.4f}")
