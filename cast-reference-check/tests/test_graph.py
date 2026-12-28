import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import build_graph as B
import wiki_parse as W


@pytest.fixture(scope="module")
def g():
    t, r, l = B.load("raw/triples.json"), B.load("name_rules.json"), B.load("person_links.json")
    return dict(before=B.before_graph(t), schema=B.after_graph(t, r, l), after=B.after_graph(t, r, l, B.load("dramas.json"), B.load("drama_works.json")))


def pair(edges, r, a, b):
    return next((e["props"] for e in edges if e["r"] == r and (e["h"], e["t"]) in ((a, b), (b, a))), None)


def test_표기만_다른_작품은_합친다(g):
    p = pair(g["schema"]["edges"], "SUPERVISED", "봉준호", "고아성")
    assert p["count"] == 2


def test_이름만_같은_작품은_나눈다(g):
    assert pair(g["after"]["edges"], "SUPERVISED", "김지운", "권해효") is None
    assert {"선물 (2001)", "선물 (2009)"} <= set(g["after"]["works"])


def test_동명이인_감독을_나눈다(g):
    who = {e["h"] for e in g["after"]["edges"] if e["r"] == "DIRECTED" and e["t"] == "극한직업"}
    assert who == {"이병헌 (영화 감독)"}


def test_드라마는_자료를_더한_그래프에만_있다(g):
    f = lambda k: pair(g[k]["edges"], "PEER_OF", "고아성", "권해효")
    assert "자체발광 오피스 (2017 드라마)" in f("after")["works"]
    assert not any("드라마" in w for w in f("schema")["works"])
    assert any("사랑의 향기" in w for w in pair(g["after"]["edges"], "PEER_OF", "이병헌", "전도연")["works"])


def test_확정_못한_이름은_남기지_않는다(g):
    assert not [x for x in g["after"]["log"] if x["처리"] == "확인 필요"]


def test_사람이_자기_자신과_이어지지_않는다(g):
    assert not [e for e in g["after"]["edges"] if e["h"] == e["t"] and e["r"] in ("SUPERVISED", "PEER_OF")]


def test_친밀도는_소규모_최근_주연일수록_높다():
    assert B.closeness(2020, 10, False) > B.closeness(2020, 100, False)
    assert B.closeness(2020, 10, False) > B.closeness(1990, 10, False)
    assert B.closeness(2020, 10, False) > B.closeness(2020, 10, True)


def test_표의_rowspan을_푼다():
    t = '{| class="wikitable"\n|-\n! 연도\n! 방송사\n! 제목\n|-\n| rowspan=2| 1990 || KBS || [[가 (드라마)|가]]\n|-\n| MBC\n| 나\n|}'
    r = W.parse_table(t)
    assert [(W.clean(x["연도"]), W.clean(x["방송사"]), W.clean(x["제목"])) for x in r] == [("1990", "KBS", "가"), ("1990", "MBC", "나")]


def test_더빙_성우와_화면해설은_동료가_아니다(g):
    who = {e["h"] for k in ("schema", "after") for e in g[k]["edges"] if e["r"] == "ACTED_IN"}
    assert not who & {"이소베 츠토무", "하야카와 히로시", "탁원제", "유강진"}
    assert "최민식" in who
