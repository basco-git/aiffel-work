"""충무로 평판조회 에이전트 데모 화면 (streamlit run app.py)"""
import json

import streamlit as st

import agent
import visualize

st.set_page_config(page_title="충무로 평판조회", page_icon="🎬", layout="wide")
NAMES = {"after": "바꾼 뒤 (드라마·인연 포함)", "schema": "스키마만 변경", "before": "바꾸기 전"}
EXAMPLES = ["고아성의 평판은 누구에게 물어야 하나요?", "박찬욱 감독만 아는데 황정민에게 닿는 길은?", "고아성과 권해효가 함께 나온 드라마는?", "김지운 감독에게 권해효의 평판을 물어도 되나요?"]


@st.cache_data(show_spinner=False)
def run(question, graph, write=False):
    return agent.ask(question, graph, write)


def draw(edges, center, height=460):
    st.iframe(visualize.to_html(edges, center, f"{height - 20}px"), height=height)


st.title("충무로 평판조회")
st.write("캐스팅 후보의 평판을 **누구에게 물어야 할지** 영화·드라마 그래프에서 찾습니다.")
# 탭은 숨은 화면까지 미리 그려 그래프가 크기 0에서 배치된다. 고른 화면만 그린다
view = st.segmented_control("화면", ["물어보기", "그래프 전후 비교"], default="물어보기", required=True, label_visibility="collapsed")

if view == "물어보기":
    st.session_state.setdefault("q", EXAMPLES[0])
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
                cols = [c for c in ("구간", "이름", "관계", "편수", "작품", "점수", "생존") if any(c in x for x in r["rows"])]
                st.dataframe([{c: (", ".join(x[c]) if c == "작품" else x.get(c, "")) for c in cols} for x in r["rows"]], hide_index=True)
                for x in r["rows"]:
                    if x.get("원문근거"):
                        st.caption(f"{x['이름']} 원문 근거: “{x['원문근거']}”")
                st.subheader(f"조회한 삼중항 {len(r['triples'])}개")
                st.dataframe([{"주어": e["h"], "관계": e["r"], "목적어": e["t"], "속성": json.dumps(e["props"], ensure_ascii=False), "출처 문서": ", ".join(filter(None, e["sources"])) or "계산"} for e in r["triples"]],
                             hide_index=True)
            with b:
                st.subheader("조회한 부분 그래프")
                draw(r["triples"], r["people"][0])
                st.caption("주황: 감독 → 배우 · 파랑: 동료 · 보라: 원문에 적힌 추천·발탁 인연 · 회색: 출연·연출")
            if r["intent"] == "referees":
                if st.button("질문지 만들기", type="primary", help="이 버튼을 누를 때만 AI를 한 번 부릅니다. 같은 질문은 저장된 답을 씁니다."):
                    with st.spinner("질문지를 쓰는 중"):
                        w = run(q.strip(), g, True)
                    c, d = st.columns(2)
                    c.markdown("**감독에게**\n" + "\n".join(f"1. {x}" for x in w["sheet"]["boss_questions"]))
                    d.markdown("**동료에게**\n" + "\n".join(f"1. {x}" for x in w["sheet"]["peer_questions"]))
                    st.info(f"{agent.NOTICE} ({w['note']})")
        with st.expander("에이전트가 지나온 길"):
            st.write("\n".join(f"{i}. {t}" for i, t in enumerate(r["trace"], 1)))
    st.caption("받은 영화 문서 80건과 주요 배우 10명의 드라마 목록 안에서만 답합니다. 실제 평판은 만들어 내지 않습니다. 자료: 한국어 위키백과(CC BY-SA 4.0).")

else:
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
