# MCP 서버 (mcp_server.py)

퇴사 처리의 **조회·계산 도구**를 MCP(stdio)로 노출합니다. 웹 서비스의 같은 코드(`app/tools`)를 그대로 호출하므로 계산 결과가 같습니다. 가상 직원 데이터만 사용합니다.

## 노출하는 도구 (6개)

| 도구 | 하는 일 | 필수 인자 |
|---|---|---|
| `find_employee` | 이름·사번으로 직원 조회 | query |
| `calc_leave_payout` | 미사용 연차 일수·수당 | employee_id |
| `calc_retirement` | 퇴직금 또는 DC 미납 부담금 | employee_id, resign_date, **ref_date** |
| `check_loss_code` | 퇴사 경위 범주와 상실사유 코드 대조 | category, input_code |
| `calc_loss_report_deadlines` | 4대보험 상실신고 기한·초과·임박 | employee_id, resign_date, **ref_date** |
| `get_offboarding_status` | 인수인계·계정·장비 회수 현황 | employee_id |

- 도구 설명은 `app/tools/schemas.py`의 자세한판을 그대로 쓰고 "MCP 안내" 한 줄을 덧붙입니다.
- 업무 기준일 `ref_date`는 필수 인자입니다. 서버가 오늘 날짜를 읽지 않아 같은 입력이면 항상 같은 결과가 나옵니다.
- 호출마다 상태가 없습니다(무상태). 직원은 사번이 존재하면 확정으로 봅니다.

## 노출하지 않는 도구와 이유

| 도구 | 이유 |
|---|---|
| `apply_hr_update` | 인사·급여 시스템에 쓰는 도구입니다. MCP 클라이언트에는 웹 화면 같은 **승인 단계가 없으므로** 에이전트가 승인 없이 반영할 수 있게 됩니다. 쓰기 권한은 최소화했습니다. |
| `create_documents` | 파일을 만드는 쓰기 도구이고, 검토(`review_package`)와 승인 대기 흐름이 웹 서비스의 루프 안에 있습니다. |
| `request_human_input` | 질문·재개는 웹 서비스 에이전트 루프의 상태 저장에 의존합니다. MCP에서는 오류 메시지를 사용자에게 그대로 알리는 방식으로 대신합니다. |

## 설치

MCP 서버에만 필요하며 웹 서비스 배포(`requirements.txt`)에는 필요 없습니다.

```
py -3.14 -m pip install mcp
```

(2026-12-14 `py -3.14`에서 mcp 2.3.0 설치·동작 확인. 서버는 2.x의 `mcp.server.mcpserver.MCPServer`를 씁니다. 1.x에는 이 모듈이 없습니다.)

## Claude Desktop 등록

`claude_desktop_config.json`의 `mcpServers`에 아래를 추가합니다(경로는 본인 환경에 맞게 바꿉니다).

```json
{
  "mcpServers": {
    "offboarding-tools": {
      "command": "py",
      "args": ["-3.14", "C:\\Users\\82109\\Documents\\aiffel_AIagent\\aiffel-work\\my-domain-workflow\\mcp_server.py"]
    }
  }
}
```

## Claude Code 등록

```
claude mcp add offboarding-tools -- py -3.14 C:\Users\82109\Documents\aiffel_AIagent\aiffel-work\my-domain-workflow\mcp_server.py
```

확인: `claude mcp list`. 사용 예: "E001 직원이 2026-12-31에 퇴사하면 퇴직금은? 기준일은 2026-12-14." (결과 14,289,845원, 평균임금 기준)

## 시험

`py -3.14 -m pytest tests/test_mcp_server.py -q` (mcp 패키지가 없으면 건너뜀)
