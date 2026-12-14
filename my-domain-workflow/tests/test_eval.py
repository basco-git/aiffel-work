from eval import run_eval
from tests.fake_llm import FakeLLM, s1_script


def test_run_one_s1_with_fake(tmp_path):
    _, scs = run_eval.load_scenarios(["S1"])
    cfg = {"provider": "custom", "tool_desc": "short", "review": True, "name": "t"}
    row = run_eval.run_one(scs[0], cfg, lambda s: FakeLLM(s1_script()), tmp_path)
    assert row["통과"] == "예" and row["멈춘 횟수"] == 0 and row["최종상태"] == "done"
    assert row["기준일"] == "2026-12-14"
