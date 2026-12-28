"""충무로 캐스팅 보드 데모 화면 (streamlit run app.py)"""
import collections
import datetime
import json
import os

import streamlit as st

import agent
import casting
import chat_agent
import llm
import visualize

st.set_page_config(page_title="충무로 캐스팅 보드", page_icon="🎬", layout="wide")
NAMES = {"after": "바꾼 뒤 (드라마·인연 포함)", "schema": "스키마만 변경", "before": "바꾸기 전"}
EXAMPLES = ["북한 사람 역할을 한 배우는 누구?", "고아성의 평판은 누구에게 물어야 하나요?", "박찬욱 감독만 아는데 황정민에게 닿는 길은?"  , "김지운 감독에게 권해효의 평판을 물어도 되나요?"]


PUBLIC = os.getenv("PUBLIC_DEMO") == "1"       # 공개 서버: 보드를 파일에 남기지 않고 AI 사용 횟수를 제한한다
SESSION_LIMIT, DAILY_LIMIT = int(os.getenv("SESSION_LIMIT", "10")), int(os.getenv("DAILY_LIMIT", "100"))
CHAT_EXAMPLES = ["경찰 역할을 해 본 40~50대 여배우 찾아줘", "천만 영화에 나온 배우 중에 북한 사람 역할을 한 사람은?", "그럼 송강호의 평판은 누구한테 물어보면 돼?", "나는 박찬욱 감독만 아는데 송강호를 소개받을 수 있을까?"]
TOOL_NAMES = {"find_role_actors": "역할로 배우 찾기", "find_candidates": "조건으로 후보 찾기", "actor_profile": "배우 정보 보기", "find_referees": "평판을 물을 사람 찾기", "common_works": "함께한 작품 찾기", "intro_path": "소개 경로 찾기", "explore": "그래프 둘러보기", "write_questions": "질문지 만들기"}


def triple_table(edges):
    st.dataframe([{"주어": e["h"], "관계": e["r"], "목적어": e["t"], "속성": json.dumps(e["props"], ensure_ascii=False), "출처 문서": ", ".join(filter(None, e["sources"])) or "계산"} for e in edges], hide_index=True)


def show_turn(t, latest):
    with st.chat_message("user"):
        st.write(t["question"])
    with st.chat_message("assistant"):
        st.markdown(t["answer"].replace("~", "\\~"))
        used = " → ".join(TOOL_NAMES.get(x["도구"], x["도구"]) for x in t["steps"]) or "도구를 쓰지 않음"
        st.caption(f"{used} · 삼중항 {len(t['triples'])}개 · {t['note']} · 이번 비용 ${t['usd']:.4f}")
        if t["triples"]:
            with st.expander("조회한 그래프와 삼중항", expanded=latest):
                count = collections.Counter(n for e in t["triples"] for n in (e["h"], e["t"]))
                draw(t["triples"][:150], count.most_common(1)[0][0], 420)
                triple_table(t["triples"])


@st.cache_data(show_spinner=False)
def run_with(question, graph, write, criteria):
    agent.CRITERIA.set(dict(criteria))
    return agent.ask(question, graph, write)


def run(question, graph, write=False):
    return run_with(question, graph, write, tuple(agent.CRITERIA.get().items()))


@st.cache_resource
def usage():
    return collections.Counter()


def may_use_ai():
    """공개 서버에서 한 사람과 하루의 AI 사용 횟수를 센다. 넘으면 무료 조회로 답한다."""
    if not PUBLIC:
        return True
    day, mine = str(datetime.date.today()), st.session_state.get("ai_used", 0)
    if mine >= SESSION_LIMIT or usage()[day] >= DAILY_LIMIT:
        return False
    usage()[day] += 1
    st.session_state["ai_used"] = mine + 1
    return True


def save_board(board):
    if not PUBLIC:
        casting.save_board(board)


def criteria_box():
    with st.expander("평판조회 기준 바꾸기"):
        a, b, c = st.columns(3)
        years = {"제한 없음": None, "최근 5년": 5, "최근 10년": 10, "최근 15년": 15, "최근 20년": 20}
        limit = a.selectbox("언제 함께 일한 사람까지 물을까", list(years), help="이 기간 안에 함께한 작품이 없는 사람은 추천하지 않습니다.")
        half = b.slider("몇 년 지나면 점수를 절반으로 볼까", 3, 30, agent.DEFAULT_CRITERIA["half_life"], help="작을수록 최근에 함께 일한 사람을 먼저 추천합니다.")
        cameo = c.slider("특별출연·단역으로 만난 사이의 비중", 0.0, 1.0, agent.DEFAULT_CRITERIA["cameo_weight"], 0.1)
        st.caption("추천 순서에만 쓰입니다. 원문에 추천·발탁 기록이 있는 사람은 점수를 더 받습니다.")
    agent.CRITERIA.set(dict(half_life=half, cameo_weight=cameo, max_years=years[limit]))


def draw(edges, center, height=460):
    st.iframe(visualize.to_html(edges, center, f"{height - 20}px"), height=height)


st.title("충무로 캐스팅 보드")
st.write("배역 조건에 맞는 배우를 찾고, 그 배우의 평판을 **누구에게 물어야 할지**까지 영화·드라마 그래프에서 이어서 찾습니다.")
# 탭은 숨은 화면까지 미리 그려 그래프가 크기 0에서 배치된다. 고른 화면만 그린다
view = st.segmented_control("화면", ["캐스팅 보드", "에이전트와 대화", "전체 그래프 탐색", "그래프 전후 비교", "무료 조회"], default="캐스팅 보드", required=True, label_visibility="collapsed")

criteria_box()


def referee_text(name):
    r = run(f"{name}의 평판은 누구에게 물어야 하나요?", "after")
    pick = lambda k: next((x["이름"] for x in r["rows"] if x["관계"] == k), "없음")
    return f"감독 {pick('감독')} · 동료 {pick('동료')}"


def board_view():
    board = st.session_state.setdefault("board", {} if PUBLIC else casting.load_board())
    left, right = st.columns([1, 3])
    with left:
        st.subheader("배역 조건")
        part = st.text_input("캐스팅할 배역", "강력반 형사", max_chars=30)
        role = st.selectbox("해 본 역할", ["상관없음", *agent.ROLE_WORDS], index=2)
        word = st.text_input("배역 설명에서 찾을 말", placeholder="예: 이순신, 국정원", help="입력하면 '해 본 역할' 대신 씁니다.")
        gender = st.segmented_control("성별", ["상관없음", "여성", "남성"], default="상관없음", required=True)
        any_age = st.checkbox("나이 상관없음", True)
        age = st.slider("나이 (올해 - 출생 연도)", 10, 90, (30, 59), disabled=any_age)
        hit = st.selectbox("출연한 흥행작", ["상관없음", "관객 100만 이상", "관객 500만 이상", "천만 영화"])
        award = st.selectbox("연기상", ["상관없음", "모두", *AWARDS], format_func=lambda x: "한 번이라도 수상" if x == "모두" else x)
        genre = st.selectbox("출연한 장르", ["상관없음", *GENRES])
        near = st.selectbox("함께 일한 사람", ["상관없음", *PEOPLE], help="이 사람과 같은 작품을 한 배우만 남깁니다.")
        sort = st.selectbox("정렬", casting.SORTS)
    none = lambda x: "" if x == "상관없음" else x
    hits, unknown = casting.search(role=word.strip() or none(role), gender=none(gender), age_min=None if any_age else age[0], age_max=None if any_age else age[1],
                                   award=none(award), min_audience={"관객 100만 이상": 10**6, "관객 500만 이상": 5 * 10**6, "천만 영화": 10**7}.get(hit, 0),
                                   genre=none(genre), works_with=none(near), sort=sort)
    with right:
        st.subheader(f"후보 {len(hits)}명")
        if unknown:
            st.caption(f"다른 조건은 맞지만 성별이나 나이를 확인하지 못해 뺀 사람 {len(unknown)}명: {', '.join(unknown[:12])}" + (" 등" if len(unknown) > 12 else ""))
        if not hits:
            st.warning("조건에 모두 맞는 배우가 이 자료에 없습니다. 조건을 하나씩 풀어 보세요.")
        else:
            st.dataframe([casting.row(x) for x in hits], hide_index=True, height=300)
            names = [x["이름"] for x in hits]
            chosen = st.multiselect("보드에 담을 후보", names, placeholder="이름을 고르세요")
            if st.button("보드에 담기", type="primary", disabled=not chosen or not part.strip()):
                save_board(casting.add_cards(board, part.strip(), chosen))
                st.rerun()
            who = st.selectbox("근거를 볼 후보", names)
            a, b = st.columns([2, 3])
            with a:
                p = casting.profile(who)
                st.markdown(f"**{who}** · {p['성별'] or '성별 미확인'} · {str(p['출생']) + '년생, 올해 ' + str(p['나이']) + '세' if p['나이'] else '나이 미확인'}")
                st.write("평판을 물을 사람: " + referee_text(who))
                for k, xs in p["역할"].items():
                    st.write(f"{k}: " + ", ".join(f"{x['배역']}({casting.short(x['작품'])})" for x in xs[:4]))
                for x in p["연기상"][:5]:
                    st.write(f"수상: {x['연도']} {x['상']} {x['부문']}")
                for x in p["흥행작"][:4]:
                    st.write(f"관객 {x['관객']:,}명" + (f" · 매출 {x['매출액'] / 10**8:,.0f}억 원" if x["매출액"] else "") + f": {casting.short(x['작품'])}" + (" (특별출연)" if x["특별출연"] else ""))
            with b:
                draw(casting.evidence(who), who, 380)
            with st.expander("조회한 삼중항"):
                triple_table(casting.evidence(who))
    st.divider()
    st.subheader("캐스팅 보드")
    if not any(board.values()):
        st.info("위에서 후보를 골라 담으면 배역마다 진행 단계를 나눠 볼 수 있습니다.")
        return
    shown = st.selectbox("배역", [k for k, v in board.items() if v])
    cards = board[shown]
    for col, stage in zip(st.columns(len(casting.STAGES)), casting.STAGES):
        with col:
            here = [c for c in cards if c["단계"] == stage]
            st.markdown(f"**{stage}** {len(here)}명")
            for c in here:
                with st.container(border=True):
                    p, key = casting.profile(c["이름"]), f"{shown}-{c['이름']}"
                    st.markdown(f"**{c['이름']}** {p['성별'] or ''} {str(p['나이']) + '세' if p['나이'] else '나이 미확인'}")
                    st.caption(referee_text(c["이름"]))
                    to = st.selectbox("단계", casting.STAGES, casting.STAGES.index(stage), key=key + stage)
                    memo = st.text_input("메모", c["메모"], key=key + "메모", max_chars=100)
                    out = st.button("빼기", key=key + "빼기")
                    if out or to != stage or memo != c["메모"]:
                        if out:
                            cards.remove(c)
                        else:
                            c.update(단계=to, 메모=memo)
                        save_board(board)
                        st.rerun()
    if len(cards) > 1:
        st.markdown("**후보끼리의 호흡**")
        st.dataframe(casting.chemistry([c["이름"] for c in cards]), hide_index=True)
    st.download_button("보드 내려받기(JSON)", json.dumps(board, ensure_ascii=False, indent=1), "casting_board.json")
    st.caption(agent.NOTICE + (" 보드는 저장되지 않습니다. 창을 닫기 전에 내려받으세요." if PUBLIC else " 보드는 이 컴퓨터의 data/board.json에만 저장됩니다."))


if view == "캐스팅 보드":
    G = agent.graph("after")
    AWARDS = [a for a, _ in collections.Counter(e["t"] for e in G.edges if e["r"] == "WON_AWARD" and e["h_type"] == "Person").most_common(12)]
    GENRES = [a for a, _ in collections.Counter(e["t"] for e in G.edges if e["r"] == "HAS_GENRE").most_common(20)]
    PEOPLE = sorted(G.people, key=lambda n: -len(G.by[n]))[:150]
    board_view()

elif view == "에이전트와 대화":
    turns = st.session_state.setdefault("turns", [])
    asked = None
    for col, ex in zip(st.columns(len(CHAT_EXAMPLES)), CHAT_EXAMPLES):
        if col.button(ex, width="stretch"):
            asked = ex
    for i, t in enumerate(turns):
        show_turn(t, i == len(turns) - 1)
    asked = st.chat_input("찾는 역할이나 배우를 물어보세요", max_chars=300) or asked
    if asked:
        history = [m for t in turns for m in (dict(role="user", content=t["question"]), dict(role="assistant", content=t["answer"]))]
        cost = llm.spent()
        with st.spinner("그래프를 조회하는 중"):
            r = chat_agent.chat(asked, history) if may_use_ai() else {**run(asked, "after"), "note": "AI 사용 횟수를 다 써서 무료 조회로 답함"}
        turns.append(dict(question=asked, answer=r["answer"], steps=r.get("steps", []), triples=r.get("triples", []), note=r.get("note", ""), usd=llm.spent() - cost))
        st.rerun()
    if turns:
        st.button("새 대화", on_click=turns.clear)
    st.caption(f"질문마다 AI를 부릅니다. 지금까지 ${llm.spent():.4f}, 상한 ${llm.MAX_USD}. 이 자료에 있는 내용만 답하며 실제 평판은 만들어 내지 않습니다. 자료: 한국어 위키백과(CC BY-SA 4.0), 영화진흥위원회 KOBIS.")

elif view == "무료 조회":
    st.session_state.setdefault("q", EXAMPLES[1])
    for col, ex in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        col.button(ex, on_click=lambda e=ex: st.session_state.update(q=e), width="stretch")
    left, right = st.columns([3, 1])
    q = left.text_input("질문", key="q", max_chars=200)
    g = right.selectbox("조회할 그래프", list(NAMES), format_func=NAMES.get)
    if q.strip():
        r = run(q.strip(), g)
        (st.success if r["rows"] else st.warning)(r["answer"])
        if r["rows"]:
            a, b = st.columns(2)
            with a:
                st.subheader("누구에게, 왜")
                cols = [c for c in ("구간", "이름", "성별", "나이", "맡은 배역", "흥행작", "연기상", "배역", "관계", "편수", "작품", "역할 근거", "물어볼 감독", "물어볼 동료", "점수", "생존") if any(c in x for x in r["rows"])]
                st.dataframe([{c: (", ".join(x[c]) if isinstance(x.get(c), list) else x.get(c, "")) for c in cols} for x in r["rows"]], hide_index=True)
                if r["intent"] == "role":
                    pick = st.selectbox("배우를 고르면 평판을 물어볼 사람을 자세히 찾습니다", [x["이름"] for x in r["rows"]])
                    st.button(f"{pick}의 평판을 물어볼 사람 보기", type="primary", on_click=lambda n=pick: st.session_state.update(q=f"{n}의 평판은 누구에게 물어야 하나요?"))
                for x in r["rows"]:
                    if x.get("원문근거"):
                        st.caption(f"{x['이름']} 원문 근거: “{x['원문근거']}”")
                st.subheader(f"조회한 삼중항 {len(r['triples'])}개")
                triple_table(r["triples"])
            with b:
                st.subheader("조회한 부분 그래프")
                draw(r["triples"][:150], r["people"][0] if r["people"] else r["rows"][0]["이름"])
                st.caption("주황: 감독 → 배우 · 파랑: 동료 · 보라: 원문에 적힌 추천·발탁 인연 · 청록: 맡은 역할 · 회색: 출연·연출")
            if r["intent"] == "referees":
                if st.button("질문지 만들기", type="primary", help="이 버튼을 누를 때만 AI를 한 번 부릅니다. 같은 질문은 저장된 답을 씁니다."):
                    with st.spinner("질문지를 쓰는 중"):
                        w = run(q.strip(), g, may_use_ai())
                    if not w.get("sheet"):
                        st.warning("AI 사용 횟수를 다 썼습니다. 내일 다시 이용해 주세요.")
                        st.stop()
                    c, d = st.columns(2)
                    c.markdown("**감독에게**\n" + "\n".join(f"1. {x}" for x in w["sheet"]["boss_questions"]))
                    d.markdown("**동료에게**\n" + "\n".join(f"1. {x}" for x in w["sheet"]["peer_questions"]))
                    st.info(f"{agent.NOTICE} ({w['note']})")
        with st.expander("에이전트가 지나온 길"):
            st.write("\n".join(f"{i}. {t}" for i, t in enumerate(r["trace"], 1)))
    st.caption("과제 자료, 관객 100만 명을 넘은 한국 영화(2004년 이후), 주요 배우 10명의 드라마 안에서만 답합니다. 실제 평판은 만들어 내지 않습니다. 자료: 한국어 위키백과(CC BY-SA 4.0), 영화진흥위원회 KOBIS.")

elif view == "그래프 전후 비교":
    who = st.selectbox("시작할 사람", ["고아성", "권해효", "김혜수", "마동석", "송강호", "유아인", "이병헌", "전도연", "최민식", "황정민"])
    st.write(f"시작 노드 {who}, 반경 1, 노드 상한 {visualize.CAP}, 같은 배치 씨앗으로 그립니다.")
    for col, name in zip(st.columns(2), ("before", "after")):
        es = visualize.neighborhood(agent.graph(name).edges, who)
        with col:
            st.subheader(NAMES[name])
            st.write(f"이어진 관계 **{len(es)}개**")
            draw(es, who, 560)
    st.subheader("전체 개수 변화")
    s = json.loads((agent.ROOT / "data/graph/stats.json").read_text(encoding="utf-8"))
    st.dataframe([{"항목": k.strip("_"), **{NAMES[n]: s[n].get(k, 0) for n in ("before", "schema", "after")}} for k in sorted(set().union(*s.values()))], hide_index=True)

else:
    st.write("작품·수상·장르·주제·배경·제작사·역할까지, 자료에 있는 모든 관계를 찾아볼 수 있습니다.")
    st.iframe((agent.ROOT / "explorer/index.html").read_text(encoding="utf-8"), height=900)
