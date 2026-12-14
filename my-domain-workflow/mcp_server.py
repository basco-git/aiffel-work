"""퇴사 처리 도구를 MCP(stdio)로 노출하는 서버. 조회·계산 도구만 낸다.

- 로직은 app/tools의 기존 코드를 그대로 호출한다(복제 없음).
- apply_hr_update, create_documents, request_human_input은 노출하지 않는다.
  MCP 클라이언트에는 승인 단계가 없으므로 쓰기·파일 생성 권한은 주지 않는다.
- 업무 기준일(ref_date)이 필요한 도구는 필수 인자로 받는다(오늘 날짜를 읽지 않는다).
- 가상 직원 데이터(data/employees.json)만 쓴다.

실행: py -3.14 mcp_server.py  (stdio)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from app.store import Store  # noqa: E402
from app.tools import hr_data, registry as R, schemas  # noqa: E402

NOTE = ("\n[MCP 안내] 읽기·계산 전용입니다. 오류(error)가 오면 값을 추측하지 말고 사용자에게 그대로 알리세요. "
        "인사 시스템 반영과 문서 생성은 이 서버에서 하지 않습니다.")
EXPOSED = ["find_employee", "calc_leave_payout", "calc_retirement", "check_loss_code",
           "calc_loss_report_deadlines", "get_offboarding_status"]

_reg = R.Registry(Store(":memory:"))  # 읽기·계산만 쓰므로 저장소는 쓰이지 않는다


def _call(name: str, args: dict, ref_date: str = "2026-12-14", resign_date: str | None = None,
          employee_id: str | None = None) -> dict:
    """기존 registry 도구를 호출한다. 요청마다 새 상태를 만들고(무상태), 직원은 사번 존재를 확인해 확정한다."""
    state = R.new_state(resign_date or "", ref_date)  # 퇴사일을 요청 문장으로 넣어 '요청에 있는 날짜'로 인정
    if employee_id is not None:
        if hr_data.get_employee(employee_id) is None:
            return R.err("employee_not_found", f"직원을 찾을 수 없습니다: {employee_id}")
        state["employee_id"] = hr_data.get_employee(employee_id)["employee_id"]
    return _reg.execute(name, {k: v for k, v in args.items() if v is not None}, state, "mcp")


def find_employee(query: str) -> dict:
    return _call("find_employee", {"query": query})


def calc_leave_payout(employee_id: str) -> dict:
    return _call("calc_leave_payout", {"employee_id": employee_id}, employee_id=employee_id)


def calc_retirement(employee_id: str, resign_date: str, ref_date: str) -> dict:
    return _call("calc_retirement", {"employee_id": employee_id, "resign_date": resign_date},
                 ref_date, resign_date, employee_id)


def check_loss_code(category: str, input_code: str) -> dict:
    return _call("check_loss_code", {"category": category, "input_code": input_code})


def calc_loss_report_deadlines(employee_id: str, resign_date: str, ref_date: str) -> dict:
    return _call("calc_loss_report_deadlines", {"employee_id": employee_id, "resign_date": resign_date},
                 ref_date, resign_date, employee_id)


def get_offboarding_status(employee_id: str) -> dict:
    return _call("get_offboarding_status", {"employee_id": employee_id}, employee_id=employee_id)


_FUNCS = {f.__name__: f for f in (find_employee, calc_leave_payout, calc_retirement, check_loss_code,
                                  calc_loss_report_deadlines, get_offboarding_status)}


def build_server() -> MCPServer:
    server = MCPServer("offboarding-tools",
                       instructions="퇴사 처리 조회·계산 도구(가상 직원 데이터). 쓰기 도구는 제공하지 않습니다.")
    for name in EXPOSED:
        server.add_tool(_FUNCS[name], name=name, description=schemas.TOOLS[name]["long"] + NOTE)
    return server


if __name__ == "__main__":
    build_server().run("stdio")
