import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import agent
import casting as C
import chat_agent
import collect_casting as K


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
    assert es and all(e["sources"] and e["sources"][0].startswith(("위키백과", "위키데이터")) for e in es)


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
