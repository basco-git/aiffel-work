import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import agent
import llm


@pytest.fixture(autouse=True)
def no_api(monkeypatch):
    """시험에서는 API를 부르지 않는다."""
    calls = []
    monkeypatch.setattr(llm, "parse", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(RuntimeError("막음")))
    return calls


@pytest.mark.parametrize("q, inside, outside", [
    ("봉준호 감독과 고아성은 몇 편을 함께했나요?", "2편", "3편"),
    ("고아성과 권해효가 함께 나온 드라마는?", "자체발광 오피스", "근거가 없"),
    ("김지운 감독에게 권해효의 평판을 물어도 되나요?", "근거가 없", "선물"),
    ("배우 이병헌은 극한직업을 연출했나요?", "아니요", "네."),
    ("박찬욱 감독만 아는데 황정민에게 닿는 길은?", "박찬욱 → 류승완 → 황정민", "근거가 없"),
    ("김지운 감독과 가장 많이 함께한 배우는?", "송강호(6편", "근거가 없"),
    ("유아인을 발탁한 감독은?", "정윤철", "권해효"),
    ("변희봉 선생님께 고아성 평판을 여쭤봐도 될까요?", "2023년 사망", "근거가 없"),
    ("공유와 함께 일한 감독은?", "감독은", "근거가 없"),
    ("파묘의 김고은 평판은 누구한테 물어봐?", "정지우", "근거가 없"),
    ("송강호와 홍길동은 함께 일했나?", "근거가 없", "감독은"),
    ("권해효가 나온 드라마 뭐 있어?", "답하지 않습니다", "홍상수"),
    ("최민식과 홍길동이 함께한 작품은?", "근거가 없", "입니다"),
])
def test_답(q, inside, outside):
    a = agent.ask(q)["answer"]
    assert inside in a and outside not in a


def test_근거가_없으면_모델을_부르지_않는다(no_api):
    r = agent.ask("홍길동의 평판은 누구에게 묻나요?", write=True)
    assert not r["rows"] and not no_api


def test_모델이_실패해도_기본_질문을_준다(no_api):
    r = agent.ask("황정민의 평판은 누구에게 묻나요?", write=True)
    assert len(no_api) == 1 and r["sheet"] == agent.DEFAULT_SHEET


def test_조회하지_않은_작품을_쓴_질문지는_버린다(monkeypatch):
    monkeypatch.setattr(llm, "parse", lambda *a: dict(boss_questions=["《기생충》 현장은 어땠나요?"], peer_questions=["어땠나요?"]))
    assert agent.ask("황정민의 평판은 누구에게 묻나요?", write=True)["sheet"] == agent.DEFAULT_SHEET


def test_사망한_사람에게_물으라고_하지_않는다():
    g = agent.graph("after")
    for p in ["고아성", "권해효", "김혜수", "송강호", "이병헌", "전도연", "최민식", "황정민"]:
        assert not [r for r in agent.ask(f"{p}의 평판은 누구에게 묻나요?")["rows"] if "사망" in g.status.get(r["이름"], "")]


def test_화면이_오류_없이_뜬다():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(agent.ROOT / "app.py"), default_timeout=30).run()
    for name in ("에이전트와 대화", "전체 그래프 탐색", "그래프 전후 비교", "무료 조회"):
        next(x for x in at.segmented_control if x.label == "화면").set_value(name).run()
        assert not at.exception, name
    assert not at.exception and "배두나" in at.success[0].value
    at.text_input[0].set_value("홍길동의 평판은 누구에게 묻나요?").run()
    assert not at.exception and "근거가 없습니다" in at.warning[0].value


@pytest.mark.parametrize("q, inside, outside", [
    ("북한인 역할 한 배우 누구?", "최민식(인민군 대좌", "권새일"),
    ("송강호가 북한 사람 역할을 한 적 있나?", "공동경비구역", "근거가 없"),
    ("이순신 역은 누가 했어?", "박해일", "김성규"),
    ("우주비행사 역할 한 배우는?", "근거가 없", "입니다:"),
])
def test_역할_질문(q, inside, outside):
    a = agent.ask(q)["answer"]
    assert inside in a and outside not in a


def test_역할로_찾은_배우마다_물어볼_사람이_있고_사망자는_없다():
    g = agent.graph("after")
    rows = agent.ask("북한 사람 역할을 한 배우는?")["rows"]
    assert rows and all(r["물어볼 감독"] != "없음" or r["물어볼 동료"] != "없음" for r in rows)
    assert not [r for r in rows for k in ("물어볼 감독", "물어볼 동료") if "사망" in g.status.get(r[k], "")]
