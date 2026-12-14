"""MCP 서버 시험. mcp 패키지가 없으면 건너뛴다."""
import asyncio
import json

import pytest

pytest.importorskip("mcp.server.mcpserver", reason="mcp 2.x 패키지가 필요합니다(pip install mcp)")

import mcp_server  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _call(server, name, args):
    r = _run(server.call_tool(name, args))
    return json.loads(r.content[0].text)


def test_tool_list_excludes_write_tools():
    names = {t.name for t in _run(mcp_server.build_server().list_tools())}
    assert names == {"find_employee", "calc_leave_payout", "calc_retirement", "check_loss_code",
                     "calc_loss_report_deadlines", "get_offboarding_status"}
    assert not names & {"apply_hr_update", "create_documents", "request_human_input"}


def test_ref_date_required():
    tools = {t.name: t for t in _run(mcp_server.build_server().list_tools())}
    assert "ref_date" in tools["calc_retirement"].input_schema["required"]
    assert "ref_date" in tools["calc_loss_report_deadlines"].input_schema["required"]


def test_calc_retirement_e001():
    r = _call(mcp_server.build_server(), "calc_retirement",
              {"employee_id": "E001", "resign_date": "2026-12-31", "ref_date": "2026-12-14"})
    assert r["ok"] and r["data"]["amount"] == 14_289_845


def test_deadlines_and_unknown_employee():
    s = mcp_server.build_server()
    d = _call(s, "calc_loss_report_deadlines", {"employee_id": "E005", "resign_date": "2026-10-20", "ref_date": "2026-12-14"})
    assert d["ok"] and len(d["data"]["overdue"]) == 4
    bad = _call(s, "calc_leave_payout", {"employee_id": "E999"})
    assert not bad["ok"] and bad["error"]["code"] == "employee_not_found"


def test_description_reuses_long_text():
    t = {x.name: x for x in _run(mcp_server.build_server().list_tools())}["check_loss_code"]
    assert "언제 쓰는가" in t.description
