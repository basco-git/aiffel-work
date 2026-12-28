import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import build_graph as B
import chat_agent as C
import llm

ROOT = Path(__file__).parent.parent


def script(monkeypatch, *replies):
    """모델 답을 정해 두고 받은 입력을 남긴다. API를 부르지 않는다."""
    seen, left = [], list(replies)
    monkeypatch.setattr(llm, "respond", lambda task, system, items, tools: seen.append((items, tools)) or left.pop(0))
    return seen


def call(name, **a):
    return dict(text="", calls=[dict(call_id="c1", name=name, arguments=json.dumps(a, ensure_ascii=False))])


say = lambda t: dict(text=t, calls=[])


def test_도구를_쓰고_삼중항을_남긴다(monkeypatch):
    script(monkeypatch, call("find_role_actors", role="북한 사람"), say(f"모두 {len(C.C.search(role='북한 사람')[0])}명이며 최민식이 《태극기 휘날리며》에 나왔습니다."))
    r = C.chat("북한 사람 역할을 한 배우는?")
    assert r["triples"] and r["steps"][0]["도구"] == "find_role_actors" and "최민식" in r["answer"]


def test_조회하지_않은_이름은_한_번_고치게_하고_또_틀리면_막는다(monkeypatch):
    seen = script(monkeypatch, call("find_referees", person="고아성"), say("김민희에게 물어보세요."), say("김민희가 좋습니다."))
    r = C.chat("고아성 평판은?")
    assert "김민희" not in r["answer"] and len(seen) == 3


def test_인원수가_다르면_고친다(monkeypatch):
    seen = script(monkeypatch, call("find_candidates", role="북한 사람"), say("2명입니다."), say("그래도 2명입니다."))
    r = C.chat("북한 사람 역할 한 배우는?")
    total = len(C.C.search(role="북한 사람")[0])
    assert len(seen) == 3 and f"모두 {total}명" in r["answer"]


def test_앞선_대화를_이어받는다(monkeypatch):
    seen = script(monkeypatch, say("송강호를 말씀하시는군요."))
    C.chat("그 배우는?", [dict(role="user", content="송강호 알려줘"), dict(role="assistant", content="송강호입니다.")])
    assert len(seen[0][0]) == 3


def test_도구를_끝없이_부르지_않는다(monkeypatch):
    seen = script(monkeypatch, *[call("find_referees", person="고아성")] * C.MAX_STEPS, say("고아성입니다."))
    C.chat("고아성 평판은?")
    assert seen[-1][1] == []


def test_모델이_멈추면_무료_조회로_답한다(monkeypatch):
    def stop(*a, **k):
        raise RuntimeError("막음")
    monkeypatch.setattr(llm, "respond", stop)
    r = C.chat("고아성의 평판은 누구에게 물어야 하나요?")
    assert "배두나" in r["answer"] and "무료 조회" in r["note"]


@pytest.mark.parametrize("name, args", [("find_referees", dict(person="홍길동")), ("explore", dict(name="없는노드이름")), ("common_works", dict(a="최민식", b="홍길동"))])
def test_없는_이름은_없다고_알린다(name, args):
    out, es = C.run_tool(name, args)
    assert out["결과"] == "없음" and not es


@pytest.mark.parametrize("name, rel", [("청룡영화상", "수상"), ("스릴러", "장르"), ("봉준호", "연출"), ("북한 사람", "맡은역할")])
def test_사람이_아닌_노드도_둘러본다(name, rel):
    assert C.run_tool("explore", dict(name=name, relation=rel))[1]


def test_역할_근거는_배역_설명에_그대로_있다():
    for r in B.load("roles.json"):
        assert "".join(r["cue"].split()) in "".join(r["text"].split())


@pytest.mark.parametrize("name", ["before", "schema", "after"])
def test_탐색_페이지에_모든_관계가_들어간다(name):
    html = (ROOT / "explorer/index.html").read_text(encoding="utf-8")
    data = json.loads(html.split("<script>const DATA=")[1].split(";\nconst T=")[0].replace("<\\/", "</"))
    assert len(data[name]["e"]) == len(B.load(f"graph/{name}.json")["edges"])


def test_한_번의_조회로_작품별_관객_수와_감독을_준다():
    out, _ = C.run_tool("explore", dict(name="나홍진", relation="연출"))
    assert next(iter(out["작품별_관객수"].items())) == ("곡성", 6879989)
    out, _ = C.run_tool("explore", dict(name="올드보이", relation="출연"))
    assert out["작품_정보"]["감독"] == ["박찬욱"]


def test_답에_섞인_조회_명령을_막는다():
    assert C.unsupported(dict(question="", evidence="", answer='확인하겠습니다.{"name":"곡성"}답입니다')) == ["도구 호출 문구"]


def test_결과가_없으면_조건을_풀었을_때의_인원을_알린다():
    out, _ = C.run_tool("find_candidates", dict(role="북한 사람", gender="여성", award="모두"))
    assert out["전체_배우_수"] == 0 and out["조건_하나를_풀면"]["award"] == 0 and out["조건_하나를_풀면"]["gender"] > 0


def test_짧은_이름을_다른_말에서_찾지_않는다():
    g = C.A.graph("after")
    assert C.A.find_names(g, "백두산에 나온 배우") == [] and C.A.find_names(g, "공유는 누구와 일했나") == ["공유"]


def test_다른_조건이_있으면_역할만으로_찾지_않는다(monkeypatch):
    total = len(C.C.search(role="북한 사람", min_audience=10**7)[0])
    script(monkeypatch, call("find_role_actors", role="북한 사람"), say(f"모두 {total}명입니다."))
    r = C.chat("천만 영화에 나온 배우 중에 북한 사람 역할을 한 사람은?")
    assert r["steps"][0]["도구"] == "find_candidates" and r["answer"] == f"모두 {total}명입니다." and total < 15
