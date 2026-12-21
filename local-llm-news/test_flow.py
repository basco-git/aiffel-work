"""네트워크·LLM 없이 검수와 예외 경로를 확인하는 시험.

실행: python test_flow.py
1) 코드 검사가 근거에 없는 숫자·인용문·출처 표시 오류를 잡는가
2) 환경 판정 공식이 MoE·양자화 파일을 맞게 계산하는가
3) 검수 통과 0건 → 기준 낮춰 채우기 → 예비 후보 발행
4) 그래도 0건 → '오늘은 새소식이 없어요.' 안내 (실행이 멈추지 않음)
"""
import json
import tempfile
from pathlib import Path

import newsletter as n

EVIDENCE = "[제목] 테스트 모델\n[모델 정보] 전체 파라미터 수 약 8.0B\n| IFEval | 91.8 |\n이 모델은 4.9GB 파일로 배포된다."
GOOD = {
    "headline": "테스트 모델 8B 공개", "summary": "8.0B 모델이 4.9GB 파일로 공개됐다.",
    "benchmarks": [{"name": "IFEval", "score": "91.8", "compared_to": "", "source_type": "제조사 발표"}],
    "variants": [{"label": "8B", "total_params_b": 8.0, "file_size_gb": 4.9}],
    "env_fit": {}, "insight": "노트북에서 바로 받아 보자.",
    "evidence_quotes": ["이 모델은 4.9GB 파일로 배포된다."],
}


def test_code_check():
    assert n.code_check(GOOD, EVIDENCE, "모델") == [], n.code_check(GOOD, EVIDENCE, "모델")
    bad = n.inject_error(GOOD)
    assert any("37.5" in p for p in n.code_check(bad, EVIDENCE, "모델")), "근거에 없는 숫자를 못 잡음"
    fake_quote = {**GOOD, "evidence_quotes": ["완전히 지어낸 인용 문장이 여기에 있습니다"]}
    assert any("인용문" in p for p in n.code_check(fake_quote, EVIDENCE, "모델"))
    aa = {**GOOD, "benchmarks": [{**GOOD["benchmarks"][0], "source_type": "Artificial Analysis"}]}
    assert any("Artificial Analysis" in p for p in n.code_check(aa, EVIDENCE, "모델"))
    assert any("커뮤니티" in p for p in n.code_check(GOOD, EVIDENCE, "커뮤니티"))
    rounded = {**GOOD, "variants": [{"label": "8B", "total_params_b": 8.0, "file_size_gb": 4.90}]}
    assert n.code_check(rounded, EVIDENCE, "모델") == [], "8.0·4.90을 근거의 8.0B·4.9GB와 같은 숫자로 보지 못함"
    fixed = json.loads(json.dumps(aa))
    n.normalize_sources(fixed, {"kind": "모델"}, EVIDENCE)
    assert fixed["benchmarks"][0]["source_type"] == "제조사 발표" and fixed["_fixes"] == 1
    kept = json.loads(json.dumps(aa))
    n.normalize_sources(kept, {"kind": "모델"}, EVIDENCE + "\n[Artificial Analysis 독립 평가] {}")
    assert kept["benchmarks"][0]["source_type"] == "Artificial Analysis"
    print("통과: 코드 검사(숫자·인용문·AA 출처·커뮤니티 출처), 숫자 형태 맞춤, 출처 표시 코드 보정")


def test_env_fit():
    moe = n.compute_env_fit([{"label": "95B-A7B", "total_params_b": 95, "file_size_gb": None}])
    assert all(v["verdict"] == "어려움" for v in moe.values())
    small = n.compute_env_fit([{"label": "ternary", "total_params_b": 26.9, "file_size_gb": 6.16}])
    assert small["cpu16"]["verdict"] == "조건부" and small["colab_t4"]["verdict"] == "가능"
    none = n.compute_env_fit([])
    assert all(v["verdict"] == "정보 부족" for v in none.values())
    print("통과: 환경 판정(MoE 전체 파라미터, 양자화 파일 크기, 정보 부족)")


def run_graph(pass_titles: set[str]) -> dict:
    """수집·선별·작성을 가짜로 바꾸고, pass_titles에 든 제목만 검수를 통과시킨다."""
    item = lambda i, t: {"id": i, "source": "시험", "kind": "모델", "title": t, "url": f"https://example.com/{i}",
                         "summary": "s", "total": 15, "reason": "r", "label": "새 모델"}
    saved = (n.collect, n.select, n.fetch_original, n.draft_one, n.check, n.aa_lookup)
    try:
        n.collect = lambda st: {"candidates": [item(0, "선정작"), item(1, "예비작")], "log": ["collect: 가짜 2건"]}
        n.select = lambda st: {"selected": [item(0, "선정작")], "reserve": [item(1, "예비작")], "log": ["select: 가짜"]}
        n.fetch_original = lambda it: (EVIDENCE, "가짜 원문")
        n.aa_lookup = lambda it: ""
        n.draft_one = lambda it, ev, feedback="", env=None: json.loads(json.dumps(GOOD))
        n.check = lambda d, ev, kind="": ((True, []) if CURRENT[0] in pass_titles else (False, ["시험용 강제 탈락"]))
        with tempfile.TemporaryDirectory() as tmp:
            # check는 제목을 모르므로 draft 순서대로 현재 제목을 기록해 둔다
            orig_verify = n.verify

            def verify(st):
                for rec in st.get("drafts", []):
                    CURRENT[0] = rec["item"]["title"]
                    sub = {**st, "drafts": [rec]}
                    out = orig_verify(sub)
                    st = {**st, "verified": out["verified"], "log": st.get("log", []) + out["log"]}
                return {"verified": st.get("verified", []), "log": st["log"][-6:]}

            n.verify = verify
            state = n.build_graph().invoke({"run_dir": tmp, "dry_run": True, "log": []})
            n.verify = orig_verify
            payload = json.loads((Path(tmp) / "discord_payload.json").read_text(encoding="utf-8"))
        return {"state": state, "payload": payload}
    finally:
        n.collect, n.select, n.fetch_original, n.draft_one, n.check, n.aa_lookup = saved


CURRENT = [""]


def test_fallback_fills():
    out = run_graph(pass_titles={"예비작"})
    titles = [r["item"]["title"] for r in out["state"]["verified"]]
    assert out["state"]["fallback_used"] and titles == ["예비작"], titles
    assert out["payload"][0]["embeds"], "예비 후보가 발행되지 않음"
    print("통과: 검수 0건 → 기준 낮춰 채우기 → 예비 후보 발행")


def test_no_news():
    out = run_graph(pass_titles=set())
    assert out["state"]["fallback_used"] and not out["state"]["verified"]
    assert n.NO_NEWS_MESSAGE in out["payload"][0]["content"]
    print(f"통과: 그래도 0건 → '{n.NO_NEWS_MESSAGE}' 안내 발행(실행 멈춤 없음)")


def test_multi_channel():
    """웹훅 2개: 한쪽이 실패해도 다른 쪽은 발송, 둘 다 실패하면 실행 실패."""
    import os

    class R:
        def __init__(self, code):
            self.status_code = code

    saved_post, saved_env = n.requests.post, os.environ.get("DISCORD_WEBHOOK_URL")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            n.requests.post = lambda url, **kw: R(404 if "bad" in url else 204)
            os.environ["DISCORD_WEBHOOK_URL"] = "https://example.com/good, https://example.com/bad"
            out = n.publish({"run_dir": tmp, "verified": [], "dry_run": False})
            assert out["published"]["channels"] == 1 and "실패" in out["log"][1], out
            os.environ["DISCORD_WEBHOOK_URL"] = "https://example.com/bad1,https://example.com/bad2"
            try:
                n.publish({"run_dir": tmp, "verified": [], "dry_run": False})
                raise AssertionError("모든 채널 실패인데 예외가 없음")
            except RuntimeError as exc:
                assert "모든 Discord 채널 발송 실패" in str(exc)
    finally:
        n.requests.post = saved_post
        if saved_env is None:
            os.environ.pop("DISCORD_WEBHOOK_URL", None)
        else:
            os.environ["DISCORD_WEBHOOK_URL"] = saved_env
    print("통과: 채널 2개 동시 발송(한쪽 실패 시 계속, 모두 실패 시 실행 실패)")


if __name__ == "__main__":
    test_code_check()
    test_env_fit()
    test_fallback_fills()
    test_no_news()
    test_multi_channel()
    print("모든 시험 통과")
