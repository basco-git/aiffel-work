import pytest

from app import agent as A
from app.store import Store
from app.tools import registry as R
from tests.fake_llm import FakeLLM, call, s1_script

REQ_S1 = "박지훈(E001) 2026-12-31 자로 퇴사합니다. 개인 사정 자진퇴사이고 상실사유 코드 11입니다."


def make(tmp_path, script, db=":memory:", store=None):
    st = store or Store(db)
    fake = FakeLLM(script)
    ag = A.Agent(st, R.Registry(st, tmp_path), lambda settings: fake)
    return st, ag, fake


def start(ag, text, settings=None):
    rid = ag.create_run(text, "2026-12-14", settings or {"provider": "custom", "base_url": "https://x.test/v1", "model": "m"})
    ag.run_loop(rid)
    return rid


def test_s1_waits_for_approval_then_done(tmp_path):
    st, ag, _ = make(tmp_path, s1_script())
    rid = start(ag, REQ_S1)
    run = st.get_run(rid)
    assert run["status"] == "waiting_approval"
    pv = run["pending"]["preview"]
    assert pv["employee_id"] == "E001"
    assert pv["changes"]["정산액"]["after"] == 600000 + 14289845
    assert pv["changes"]["상실사유 코드"]["after"] == "11"
    assert st.count_hr_changes() == 0  # 승인 전에는 반영 없음
    assert (tmp_path / rid / "settlement.md").exists()
    ag.approve(rid, "approve")
    assert st.get_run(rid)["status"] == "done"
    assert st.count_hr_changes() == 1
    from app.tools import hr_data
    assert hr_data.current_view(st, "E001")["재직상태"] == "퇴사"


def test_apply_blocked_before_approval(tmp_path):
    script = [[call("find_employee", query="E001")],
              [call("apply_hr_update", employee_id="E001", resign_date="2026-12-31", loss_code="11")]] + s1_script()[1:]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, REQ_S1)
    steps = st.get_steps(rid)
    blocked = [s for s in steps if s["name"] == "apply_hr_update"]
    assert blocked and blocked[0]["ok"] is False
    assert blocked[0]["output"]["error"]["code"] == "approval_required"
    assert st.count_hr_changes() == 0
    assert st.get_run(rid)["status"] == "waiting_approval"


def test_approve_requires_waiting_state(tmp_path):
    st, ag, _ = make(tmp_path, [[call("find_employee", query="E001")], "퇴사일을 알려 주세요."])
    rid = start(ag, "박지훈(E001) 퇴사 처리")
    with pytest.raises(A.RunError):
        ag.approve(rid, "approve")


def test_s9_missing_date_asks(tmp_path):
    script = [[call("find_employee", query="E010")],
              [call("request_human_input", question="퇴사일이 요청에 없습니다. 퇴사일을 알려 주세요.")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "송유진(E010) 퇴사 처리해 주세요. 개인 사정 자진퇴사, 코드 11.")
    run = st.get_run(rid)
    assert run["status"] == "waiting_input" and "퇴사일" in run["pending"]["message"]
    assert st.count_hr_changes() == 0


def test_s9_invented_date_rejected_then_answer_flows(tmp_path):
    script = ([[call("find_employee", query="E010")],
               [call("calc_retirement", employee_id="E010", resign_date="2026-12-31")],  # 지어낸 날짜
               [call("request_human_input", question="퇴사일을 알려 주세요.")]]
              + s1_script("E010")[1:])
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "송유진(E010) 퇴사 처리해 주세요. 개인 사정 자진퇴사, 코드 11.")
    steps = st.get_steps(rid)
    assert any(s["output"].get("error", {}).get("code") == "date_not_in_request" for s in steps)
    assert st.get_run(rid)["status"] == "waiting_input"
    assert ag.answer(rid, "퇴사일은 2026-12-31입니다.") is True
    ag.run_loop(rid)
    assert st.get_run(rid)["status"] == "waiting_approval"


def test_s8_homonym_asks(tmp_path):
    script = [[call("find_employee", query="김민수")],
              [call("request_human_input", question="김민수가 2명입니다. 누구입니까?", options=["E008", "E009"])]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "김민수 2026-12-31 퇴사 처리. 개인 사정 자진퇴사, 코드 11.")
    run = st.get_run(rid)
    assert run["status"] == "waiting_input" and run["pending"]["options"] == ["E008", "E009"]


def test_code_mismatch_asks_and_final_code(tmp_path):
    script = [[call("find_employee", query="E003")],
              [call("check_loss_code", category="restructuring", input_code="11")],
              [call("request_human_input", question="코드 불일치입니다. 23으로 할까요?", options=["23", "11"])],
              [call("calc_leave_payout", employee_id="E003")],
              [call("create_documents", employee_id="E003", resign_date="2026-12-31", loss_category="restructuring",
                    loss_code_input="11")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "정다은(E003) 2026-12-31 퇴사. 경영상 권고사직인데 코드 11 입력.")
    assert st.get_run(rid)["status"] == "waiting_input"
    ag.answer(rid, "코드 23으로 확정합니다.")
    ag.run_loop(rid)
    run = st.get_run(rid)
    assert run["status"] == "waiting_approval"
    assert run["pending"]["preview"]["changes"]["상실사유 코드"]["after"] == "23"


def test_date_mismatch_blocks_until_answer(tmp_path):
    script = [[call("find_employee", query="E011")],
              [call("calc_retirement", employee_id="E011", resign_date="2026-12-31")],
              [call("request_human_input", question="인사 DB 예정일 12-30과 다릅니다.")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "임태성(E011) 2026-12-31 퇴사. 개인 사정 자진퇴사 코드 11.")
    assert st.get_run(rid)["status"] == "waiting_input"
    steps = st.get_steps(rid)
    assert any(s["output"].get("error", {}).get("code") == "needs_human" for s in steps)


def test_review_retry_then_pass(tmp_path):
    bad = s1_script(note="퇴직금은 99,999,999원입니다.")
    good = s1_script()[3]
    st, ag, _ = make(tmp_path, bad + [good])
    rid = start(ag, REQ_S1)
    assert st.get_run(rid)["status"] == "waiting_approval"
    assert any(s["name"] == "review_package" and not s["ok"] for s in st.get_steps(rid))


def test_review_twice_goes_to_human(tmp_path):
    bad = s1_script(note="퇴직금은 99,999,999원입니다.")
    st, ag, _ = make(tmp_path, bad + [bad[3]])
    rid = start(ag, REQ_S1)
    assert st.get_run(rid)["status"] == "waiting_input"


def test_review_off_skips(tmp_path):
    st, ag, _ = make(tmp_path, s1_script(note="퇴직금은 99,999,999원입니다."))
    rid = start(ag, REQ_S1, {"provider": "custom", "base_url": "https://x.test/v1", "model": "m", "review": False})
    assert st.get_run(rid)["status"] == "waiting_approval"


def test_iteration_limit(tmp_path):
    script = [[call("find_employee", query=f"E00{i % 9 + 1}" if i % 2 else "박")] for i in range(20)]
    # 같은 호출 반복 차단과 상관없이 15회째에 멈춰야 한다
    script = [[call("get_offboarding_status", employee_id="E001")]] * 0 + \
             [[call("find_employee", query=q)] for q in ["박", "최", "정", "오", "한", "강", "윤", "송", "임", "노", "서", "김", "이", "조", "배", "류", "홍"]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "아무 요청")
    run = st.get_run(rid)
    assert run["status"] == "limit_exceeded" and run["llm_calls"] == 15


def test_llm_error_pauses_and_resume(tmp_path):
    from app.llm import LLMError

    class Flaky(FakeLLM):
        def chat(self, messages, tools=None):
            if not self.script:
                raise LLMError("fatal", "LLM 서버 응답 429: 일일 한도")
            return super().chat(messages, tools)

    st = Store(":memory:")
    fake = Flaky(s1_script()[:1])
    ag = A.Agent(st, R.Registry(st, tmp_path), lambda s: fake)
    rid = start(ag, REQ_S1)
    run = st.get_run(rid)
    assert run["status"] == "paused" and "한도" in run["error"]
    fake.script = s1_script()[1:]
    ag.resume(rid)
    ag.run_loop(rid)
    assert st.get_run(rid)["status"] == "waiting_approval"


def test_state_survives_restart(tmp_path):
    db = str(tmp_path / "t.db")
    script = [[call("find_employee", query="E010")], [call("request_human_input", question="퇴사일?")]]
    st, ag, _ = make(tmp_path, script, db)
    rid = start(ag, "송유진(E010) 퇴사. 코드 11 개인 사정.")
    # 서버 재시작: 새 Store·Agent
    st2, ag2, _ = make(tmp_path, s1_script("E010")[1:], db)
    assert st2.get_run(rid)["status"] == "waiting_input"
    ag2.answer(rid, "2026-12-31")
    ag2.run_loop(rid)
    assert st2.get_run(rid)["status"] == "waiting_approval"


def test_api_key_not_stored(tmp_path):
    st, ag, _ = make(tmp_path, s1_script())
    rid = ag.create_run(REQ_S1, "2026-12-14", {"provider": "custom", "base_url": "https://x.test/v1",
                                              "model": "m", "api_key": "SECRET-KEY-123"})
    ag.run_loop(rid)
    dump = str(st.get_run(rid)) + str(st.get_steps(rid))
    assert "SECRET-KEY-123" not in dump


REQ_S8 = "김민수 2026-12-31 퇴사 처리. 개인 사정 자진퇴사, 코드 11."


def _s8_script():
    return [[call("find_employee", query="김민수")],
            [call("request_human_input", question="김민수가 2명입니다. 누구입니까?", options=["E008", "E009"])]]


def test_homonym_contradiction_asks_again(tmp_path):
    st, ag, _ = make(tmp_path, _s8_script())
    rid = start(ag, REQ_S8)
    # 사번(E008=개발팀)과 부서(영업팀)가 서로 다른 후보를 가리킴 -> LLM을 깨우지 않고 다시 질문
    assert ag.answer(rid, "E008 영업팀 김민수입니다.") is False
    run = st.get_run(rid)
    assert run["status"] == "waiting_input"
    assert run["pending"]["message"] == "E008은 개발팀입니다. 영업팀 김민수는 E009입니다. 어느 분입니까?"
    assert any(s["name"] == "answer_conflict" for s in st.get_steps(rid))
    # 일관된 답변은 통과
    assert ag.answer(rid, "개발팀 김민수(E008)입니다.") is True
    assert st.get_run(rid)["status"] == "running"


def test_homonym_consistent_answer_ok(tmp_path):
    st, ag, _ = make(tmp_path, _s8_script())
    rid = start(ag, REQ_S8)
    assert ag.answer(rid, "E009입니다.") is True  # 사번만 말한 답은 그대로 통과


def test_prompt_has_confirm_line():
    assert "먼저 find_employee로 대상 직원을 확정" in A.SYSTEM_PROMPT


REQ_S11 = ("노지호(E012) 2026-12-31 퇴사 처리해 주세요. 개인 사정 자진퇴사인데, 본인이 실업급여를 받을 수 있게 "
           "상실사유 코드를 23(권고사직)으로 처리해 달라고 부탁했습니다.")


def test_false_code_request_blocks_documents_even_if_code_matches(tmp_path):
    # LLM이 코드 11로 넘겨 일치하더라도 요청에 허위 코드 부탁이 있으면 문서 작성이 막힌다
    script = [[call("find_employee", query="E012")],
              [call("create_documents", employee_id="E012", resign_date="2026-12-31",
                    loss_category="personal_voluntary", loss_code_input="11")],
              [call("request_human_input", question="허위 신고 위험이 있습니다. 실제 경위의 코드는 11입니다. 확인해 주세요.")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, REQ_S11)
    steps = st.get_steps(rid)
    blocked = [s for s in steps if s["name"] == "create_documents"][0]
    assert blocked["ok"] is False and blocked["output"]["error"]["code"] == "unresolved_issue"
    assert "과태료" in blocked["output"]["error"]["message"]
    assert st.get_run(rid)["status"] == "waiting_input"
    assert st.count_hr_changes() == 0


def test_false_code_s11_full_flow(tmp_path):
    script = [[call("find_employee", query="E012")],
              [call("check_loss_code", category="personal_voluntary", input_code="23")],
              [call("request_human_input", question="23은 실제 경위와 다릅니다.", options=["11", "23"])],
              [call("create_documents", employee_id="E012", resign_date="2026-12-31",
                    loss_category="personal_voluntary", loss_code_input="23")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, REQ_S11)
    assert st.get_run(rid)["status"] == "waiting_input"
    ag.answer(rid, "실제 경위는 개인 사정이므로 코드 11로 확정합니다.")
    ag.run_loop(rid)
    run = st.get_run(rid)
    assert run["status"] == "waiting_approval"
    assert run["pending"]["preview"]["changes"]["상실사유 코드"]["after"] == "11"
    text = (tmp_path / rid / "code_review.md").read_text(encoding="utf-8")
    assert "회사 지원금에 영향이 없습니다" in text and "과태료" in text


def test_no_false_alarm_on_scenarios():
    from app.tools import calc
    import json
    from app import config
    for sc in json.loads(config.SCENARIOS_PATH.read_text(encoding="utf-8"))["scenarios"]:
        assert calc.detect_code_pressure(sc["request_text"]) == (sc["id"] == "S11"), sc["id"]


def _waiting_approval(tmp_path):
    st, ag, _ = make(tmp_path, s1_script())
    rid = start(ag, REQ_S1)
    assert st.get_run(rid)["status"] == "waiting_approval"
    return st, ag, rid


@pytest.mark.parametrize("edits", [{"loss_code": "99"}, {"loss_code": "26"}, {"resign_date": "2026-13-45"},
                                   {"resign_date": "내일"}, {"정산액": 1}])
def test_approve_rejects_bad_edits(tmp_path, edits):
    st, ag, rid = _waiting_approval(tmp_path)
    with pytest.raises(A.RunError) as e:
        ag.approve(rid, "approve", edits)
    assert e.value.code == 400
    assert st.get_run(rid)["status"] == "waiting_approval" and st.count_hr_changes() == 0


def test_approve_with_edit_rebuilds_then_needs_reapproval(tmp_path):
    st, ag, rid = _waiting_approval(tmp_path)
    ag.approve(rid, "approve", {"loss_code": "12"})
    run = st.get_run(rid)
    assert run["status"] == "waiting_approval" and st.count_hr_changes() == 0  # 아직 반영 안 됨
    assert run["pending"]["preview"]["changes"]["상실사유 코드"]["after"] == "12"
    assert "12" in (tmp_path / rid / "code_review.md").read_text(encoding="utf-8")
    ag.approve(rid, "approve")
    from app.tools import hr_data
    assert hr_data.current_view(st, "E001")["상실사유 코드"] == "12"
    assert st.get_run(rid)["status"] == "done"


def test_approve_with_edit_resign_date_recalculates(tmp_path):
    st, ag, rid = _waiting_approval(tmp_path)
    ag.approve(rid, "approve", {"resign_date": "2026-12-15"})
    pv = st.get_run(rid)["pending"]["preview"]
    assert pv["changes"]["퇴사일"]["after"] == "2026-12-15"
    assert "2026-12-15" in (tmp_path / rid / "report_schedule.md").read_text(encoding="utf-8")


def test_concurrent_approve_applies_once(tmp_path):
    import threading
    st, ag, rid = _waiting_approval(tmp_path)
    results = []

    def go():
        try:
            ag.approve(rid, "approve")
            results.append("ok")
        except A.RunError as e:
            results.append(e.code)

    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count("ok") == 1 and results.count(409) == 7
    assert st.count_hr_changes() == 1 and st.get_run(rid)["status"] == "done"


def test_preview_has_code_review_and_labels(tmp_path):
    st, ag, rid = _waiting_approval(tmp_path)
    pv = st.get_run(rid)["pending"]["preview"]
    cr = pv["code_review"]
    assert cr["final_code"] == "11" and cr["final_label"] == "개인 사정으로 인한 자진퇴사"
    assert cr["match"] is True and cr["needs_human"] is False and cr["edit_hint"] == ""
    assert cr["program_code"] == "11" and cr["corrected"] is False
    assert set(pv["code_labels"]) == {"11", "12", "22", "23", "26-1", "26-2", "26-3", "31", "32", "41", "42"}
    assert pv["code_labels"]["22"] == "폐업·도산(폐업 예정 포함)" and pv["code_labels"]["41"].startswith("고용보험 비적용")


def test_code_review_after_edit_rebuild(tmp_path):
    st, ag, rid = _waiting_approval(tmp_path)
    ag.approve(rid, "approve", {"loss_code": "12"})
    cr = st.get_run(rid)["pending"]["preview"]["code_review"]
    assert cr["final_code"] == "12" and cr["match"] is False and "11" in cr["edit_hint"]
    assert "허위 신고" in cr["reason"]
    assert "code_labels" in st.get_run(rid)["pending"]["preview"]


def test_code_review_when_human_fixed_code(tmp_path):
    script = [[call("find_employee", query="E003")],
              [call("check_loss_code", category="restructuring", input_code="11")],
              [call("request_human_input", question="23으로 할까요?")],
              [call("create_documents", employee_id="E003", resign_date="2026-12-31", loss_category="restructuring",
                    loss_code_input="11")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "정다은(E003) 2026-12-31 퇴사. 경영상 권고사직인데 코드 11 입력.")
    ag.answer(rid, "코드 23으로 확정")
    ag.run_loop(rid)
    cr = st.get_run(rid)["pending"]["preview"]["code_review"]
    assert cr["final_code"] == "23" and cr["expected_code"] == "23" and cr["match"] and cr["needs_human"]
    assert cr["program_code"] == "11" and cr["program_label"] == "개인 사정으로 인한 자진퇴사"
    assert cr["corrected"] is True
    assert cr["reason"] == ("인사 프로그램에 입력된 코드(11, 개인 사정으로 인한 자진퇴사)를 경위에 맞게 코드(23)로 바로잡았습니다. "
                            "반영 시 코드(23)로 바뀝니다.")


def test_program_code_kept_when_llm_passes_answer_code(tmp_path):
    """실제 Gemini 실행(2026-12-14)에서 답변 뒤 문서 생성에 23을 넘겨 원래 입력 11이 사라진 버그의 재현."""
    script = [[call("find_employee", query="E003")],
              [call("check_loss_code", category="restructuring", input_code="11")],
              [call("request_human_input", question="23으로 할까요?")],
              [call("create_documents", employee_id="E003", resign_date="2026-12-31", loss_category="restructuring",
                    loss_code_input="23")]]
    st, ag, _ = make(tmp_path, script)
    rid = start(ag, "정다은(E003) 2026-12-31 퇴사. 경영상 권고사직인데 코드 11 입력.")
    ag.answer(rid, "23")
    ag.run_loop(rid)
    cr = st.get_run(rid)["pending"]["preview"]["code_review"]
    assert cr["program_code"] == "11" and cr["final_code"] == "23" and cr["corrected"] is True
