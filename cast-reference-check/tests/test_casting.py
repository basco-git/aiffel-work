import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import agent
import build_graph as B
import casting as C
import chat_agent
import collect_casting as K
import collect_kobis as KB


def test_조건을_모두_지킨다():
    hits, unknown = C.search(role="경찰·형사", gender="여성", age_min=30, age_max=59)
    assert hits
    for x in hits:
        assert x["성별"] == "여성" and 30 <= x["나이"] <= 59 and x["역할"]
    assert not set(unknown) & {x["이름"] for x in hits}


def test_성별과_나이를_모르면_넣지_않고_따로_알린다():
    hits, unknown = C.search(gender="여성")
    assert unknown and all(C.profile(n)["성별"] is None for n in unknown)


def test_사망한_배우는_후보에_없다():
    dead = {n for n, s in agent.graph("after").status.items() if "사망" in s}
    assert dead and not dead & {x["이름"] for x in C.search()[0]}


def test_흥행_조건은_특별출연을_세지_않는다():
    for x in C.search(min_audience=10**7)[0]:
        assert x["흥행작"][0]["관객"] >= 10**7 and not x["흥행작"][0]["특별출연"]


def test_조건을_더하면_후보가_늘지_않는다():
    a = {x["이름"] for x in C.search(role="경찰·형사")[0]}
    assert {x["이름"] for x in C.search(role="경찰·형사", award="모두")[0]} <= a


def test_나이와_성별에는_출처가_있다():
    es = [e for e in agent.graph("after").edges if e["r"] in ("HAS_GENDER", "IN_AGE_GROUP", "DREW")]
    assert es and all(e["sources"] and e["sources"][0].startswith(("위키백과", "위키데이터", "KOBIS")) for e in es)


@pytest.mark.parametrize("q, want", [
    ("경찰 역할 해본 40~50대 여배우", dict(gender="여성", age_min=40, age_max=59)), ("30대 남자 배우", dict(gender="남성", age_min=30, age_max=39)),
    ("천만 영화에 나온 배우", dict(min_audience=10**7)), ("청룡영화상 받은 배우", dict(award="청룡영화상")), ("북한 사람 역할을 한 배우", {}),
])
def test_질문에서_조건을_읽는다(q, want):
    got = C.conditions(q)
    assert got == want


@pytest.mark.parametrize("s, n", [("13,019,740명 (대한민국)", 13019740), ("300만", 3000000), ("7,817,461", 7817461), ("", None)])
def test_관객_수를_읽는다(s, n):
    assert K.number(s) == n


def test_보드에_같은_사람을_두_번_담지_않는다():
    b = C.add_cards(C.add_cards({}, "형사", ["고아성"]), "형사", ["고아성", "황정민"])
    assert [c["이름"] for c in b["형사"]] == ["고아성", "황정민"] and b["형사"][0]["단계"] == "검토"


def test_보드를_저장하고_다시_읽는다(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "BOARD", tmp_path / "b.json")
    assert C.load_board() == {}
    C.save_board({"형사": []})
    assert C.load_board() == {"형사": []}


def test_대화_도구도_같은_결과를_준다():
    out, es = chat_agent.run_tool("find_candidates", dict(role="형사", gender="여성"))
    assert out["전체_배우_수"] == len(C.search(role="경찰·형사", gender="여성")[0]) and es


def test_보드_화면에서_후보를_담는다(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(C, "BOARD", tmp_path / "b.json")
    at = AppTest.from_file(str(agent.ROOT / "app.py"), default_timeout=40).run()
    assert not at.exception
    pick = next(m for m in at.multiselect if "보드" in m.label)
    pick.set_value(pick.options[:2]).run()
    next(b for b in at.button if b.label == "보드에 담기").click().run()
    assert not at.exception and len(C.load_board()["강력반 형사"]) == 2


def test_표기만_다른_같은_상은_한_번만_센다():
    a = [dict(상="청룡영화상", 부문="신인여우상", 연도="", 작품=""), dict(상="청룡영화제", 부문="신인여우상", 연도="", 작품=""), dict(상="대종상", 부문="남우주연상", 연도="2004", 작품=""),
         dict(상="대종상 영화제", 부문="남우주연상", 연도="2015", 작품="")]
    assert len(C.unique_awards(a)) == 3


KOBIS_HTML = """<table><tr><th>순위</th><th>영화명</th><th>개봉일</th><th>매출액 <a>오름차순</a></th><th>관객수 <a>오름차순</a></th></tr>
<tr><td>1</td><td><a onclick="mstView('movie','20129999');return false;">시험 &amp; 영화</a></td><td>2013-01-30</td><td>1,234,000</td><td>5,678</td></tr></table>"""


def test_KOBIS_목록을_읽는다():
    assert KB.parse(KOBIS_HTML) == [dict(제목="시험 & 영화", 개봉일="2013-01-30", 관객=5678, 매출액=1234000, 코드="20129999")]


def test_KOBIS_표에_관객수_열이_없으면_멈춘다():
    with pytest.raises(ValueError):
        KB.parse(KOBIS_HTML.replace("관객수", "점유율"))


def test_제목이_같아도_연도가_다르면_다른_영화로_본다():
    x = lambda d, n: dict(제목="하루", 개봉일=d, 관객=n, 매출액=n, 코드=d)
    box = dict(역대=[], 연도별=[x("2017-06-15", 100), x("2017-06-15", 50)])
    assert KB.candidates({"하루": 2001}, box) == {}
    assert KB.candidates({"하루 (영화)": 2017}, box)["하루 (영화)"][0]["관객"] == 150      # 해를 넘겨 상영하면 더한다


def test_KOBIS_값은_큰_쪽만_쓰고_옛_영화와_엇갈린_출생은_넣지_않는다():
    k = lambda d, n, b: dict(제목="가", 개봉일=d, 관객=n, 매출액=n, 목록="역대", 출생=b)
    cast = dict(films={w: dict(관객=100, 관객_출처="위키백과") for w in "가나"}, people={"갑": dict(문서="갑", 출생=1970, 성별="남성"), "정": dict(문서="정", 출생=1940, 성별="여성")})
    kob = {"가": k("2012-01-01", 50, {"갑": 1971, "을": 1990, "병": 1960, "정": 1980}), "나": k("2015-01-01", 300, {"병": 1961}), "다": k("2003-01-01", 10, {})}
    credits = {(p, "ACTED_IN", w): 0 for p, w in (("갑", "가"), ("정", "가"), ("을", "가"), ("병", "가"), ("병", "나"))}
    out = B.with_kobis(cast, kob, credits, [])
    assert out["films"]["가"]["관객"] == 100 and out["films"]["나"]["관객"] == 300 and "관객" not in out["films"]["다"]
    assert {n: x["출생"] for n, x in out["people"].items()} == {"갑": 1970, "정": 1980, "을": 1990, "병": None}
    assert out["people"]["정"]["성별"] == "" and out["people"]["갑"]["성별"] == "남성"


def test_KOBIS로_확정한_영화는_감독이나_배우가_일치한다():
    m = B.load("kobis_match.json")
    assert m and all(x["확인"] for x in m.values())
    assert all(1900 < y < 2026 for x in m.values() for y in x["출생"].values())      # 생일이 아니라 연도만 남긴다


@pytest.fixture
def criteria():
    yield lambda **c: agent.CRITERIA.set({**agent.DEFAULT_CRITERIA, **c})
    agent.CRITERIA.set(agent.DEFAULT_CRITERIA)


def test_기본_기준으로_다시_계산해도_저장된_점수와_같다(criteria):
    g = agent.graph("after")
    want = {k: x["score"] for k, x in g.relations("고아성").items()}
    criteria(half_life=15.0000001)
    assert {k: x["score"] for k, x in g.relations("고아성").items()} == pytest.approx(want, abs=1e-3)


def test_정한_기간_안에_함께한_사람만_추천한다(criteria):
    g = agent.graph("after")
    criteria(max_years=5)
    rows = agent.ask("송강호의 평판은 누구에게 물어야 하나요?", "after")["rows"]
    assert rows and all(any((g.works[w]["year"] or 0) >= B.NOW - 5 for w in x["작품"]) for x in rows)


def test_대화_도구가_정확한_관객_수와_배역을_준다():
    out, _ = chat_agent.run_tool("explore", dict(name="곡성", relation="흥행"))
    assert out["관계"][0][3]["audience"] == 6879989
    out, _ = chat_agent.run_tool("explore", dict(name="올드보이", relation="출연"))
    assert ["최민식", "ACTED_IN", "올드보이"] in [x[:3] for x in out["관계"]] and "오대수" in str(out)


def test_공개_서버는_AI_횟수를_넘으면_무료_조회로_답하고_보드를_파일에_쓰지_않는다(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("PUBLIC_DEMO", "1")
    monkeypatch.setenv("SESSION_LIMIT", "0")
    monkeypatch.setattr(C, "BOARD", tmp_path / "b.json")
    monkeypatch.setattr(chat_agent, "chat", lambda *a: pytest.fail("AI를 불렀다"))
    at = AppTest.from_file(str(agent.ROOT / "app.py"), default_timeout=40).run()
    at.multiselect[0].select(at.multiselect[0].options[0]).run()
    next(b for b in at.button if b.label == "보드에 담기").click().run()
    assert not at.exception and at.session_state["board"]["강력반 형사"] and not (tmp_path / "b.json").exists()
    at.segmented_control[0].set_value("에이전트와 대화").run()
    at.chat_input[0].set_value("고아성의 평판은 누구에게 물어야 하나요?").run()
    assert not at.exception and "무료 조회" in at.session_state["turns"][0]["note"]
