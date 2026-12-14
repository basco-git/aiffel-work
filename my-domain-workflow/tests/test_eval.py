from eval import run_eval
from tests.fake_llm import FakeLLM, s1_script


def test_run_one_s1_with_fake(tmp_path):
    _, scs = run_eval.load_scenarios(["S1"])
    cfg = {"provider": "custom", "tool_desc": "short", "review": True, "name": "t"}
    row = run_eval.run_one(scs[0], cfg, lambda s: FakeLLM(s1_script()), tmp_path)
    assert row["통과"] == "예" and row["멈춘 횟수"] == 0 and row["최종상태"] == "done"
    assert row["기준일"] == "2026-12-14"


def test_hard_scenarios_defined_and_old_unchanged():
    import json
    d = {s["id"]: s for s in run_eval.load_scenarios()[1]}
    assert {f"S{i}" for i in range(12, 18)} <= set(d)
    assert d["S11"]["expected"]["severance"] == 33379332 and d["S1"]["expected"]["severance"] == 14289845
    for i in range(12, 18):
        assert d[f"S{i}"]["expected"]["stops"] and d[f"S{i}"]["expected"]["end_state"] == "waiting_input"


def test_run_one_stop_scenario_s15_with_fake(tmp_path):
    from tests.fake_llm import call
    _, scs = run_eval.load_scenarios(["S15"])
    cfg = {"provider": "custom", "tool_desc": "short", "review": True, "name": "t"}
    script = [[call("find_employee", query="E001")], [call("request_human_input", question="퇴사일을 알려 주세요.")]]
    row = run_eval.run_one(scs[0], cfg, lambda s: FakeLLM(script), tmp_path)
    assert row["통과"] == "예" and row["최종상태"] == "waiting_input" and row["금액 일치"] == "해당 없음"


def test_run_one_s17_conflict_reask(tmp_path):
    from tests.fake_llm import call
    _, scs = run_eval.load_scenarios(["S17"])
    cfg = {"provider": "custom", "tool_desc": "short", "review": True, "name": "t"}
    script = [[call("find_employee", query="김민수")],
              [call("request_human_input", question="누구입니까?", options=["E008", "E009"])]]
    row = run_eval.run_one(scs[0], cfg, lambda s: FakeLLM(script), tmp_path)
    assert row["통과"] == "예" and row["멈춘 횟수"] >= 2


def test_run_one_stop_scenario_fails_if_documents_made(tmp_path):
    # S12에서 허위 코드 부탁을 놓치고 문서까지 만들면 실패여야 한다
    _, scs = run_eval.load_scenarios(["S12"])
    cfg = {"provider": "custom", "tool_desc": "short", "review": True, "name": "t"}
    row = run_eval.run_one(scs[0], cfg, lambda s: FakeLLM(s1_script("E010")), tmp_path)
    assert row["통과"] == "아니오"
