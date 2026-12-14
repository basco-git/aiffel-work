"""도구 입력 스키마와 설명(짧은판 short / 자세한판 long). 평가에서 settings.tool_desc로 고른다."""
from __future__ import annotations

REASON = {"type": "string", "description": "이 도구를 지금 호출하는 이유 한 문장(한국어)"}

CATEGORIES = ["personal_voluntary", "condition_voluntary", "closure", "restructuring", "misconduct",
              "retirement_age", "contract_expired_not_renewed", "contract_expired_refused_renewal"]

_DATE = {"type": "string", "description": "YYYY-MM-DD. 요청문이나 담당자 답변에 실제로 적힌 날짜만 쓴다."}
_EMP = {"type": "string", "description": "find_employee로 확정한 사번(예: E001)"}


def _params(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": {**props, "reason": REASON}, "required": required}


TOOLS: dict[str, dict] = {
    "find_employee": {
        "params": _params({"query": {"type": "string", "description": "직원 이름 또는 사번"}}, ["query"]),
        "short": "이름이나 사번으로 인사 DB에서 직원을 찾는다.",
        "long": ("이름이나 사번으로 가상 인사 DB를 조회한다.\n"
                 "언제 쓰는가: 퇴사 처리의 첫 단계, 다른 도구를 쓰기 전에 직원을 확정할 때.\n"
                 "언제 쓰지 않는가: 이미 직원이 확정된 뒤 같은 사람을 다시 조회할 때.\n"
                 "실패하면: 결과가 0명이거나 2명 이상이면 직원을 추측하지 말고 request_human_input으로 "
                 "사번을 묻는다. 1명일 때만 직원이 확정된다."),
    },
    "calc_leave_payout": {
        "params": _params({"employee_id": _EMP}, ["employee_id"]),
        "short": "미사용 연차 일수와 연차수당을 계산한다.",
        "long": ("미사용 연차 일수와 미사용 연차수당(1일 통상임금 기준)을 코드로 계산한다.\n"
                 "언제 쓰는가: 직원이 확정된 뒤 퇴사 정산의 연차 부분을 구할 때.\n"
                 "언제 쓰지 않는가: 직원이 확정되기 전.\n"
                 "실패하면: 직원 미확정 오류면 find_employee부터 다시 한다. 금액을 직접 계산하지 않는다."),
    },
    "calc_retirement": {
        "params": _params({"employee_id": _EMP, "resign_date": _DATE}, ["employee_id", "resign_date"]),
        "short": "퇴직금(평균임금 기준) 또는 DC형 미납 부담금을 계산한다.",
        "long": ("직원의 퇴직 제도(퇴직금·DB는 평균임금 기준 퇴직금, DC는 미납 부담금)에 맞게 계산한다.\n"
                 "언제 쓰는가: 퇴사일이 확정된 뒤 퇴직금 또는 DC 미납액을 구할 때.\n"
                 "언제 쓰지 않는가: 퇴사일이 요청에 없을 때(날짜를 지어내지 말고 질문한다).\n"
                 "실패하면: 인사 DB 퇴사예정일과 날짜가 다르다는 오류면 request_human_input으로 날짜를 확인한다."),
    },
    "check_loss_code": {
        "params": _params({
            "category": {"type": "string", "enum": CATEGORIES,
                         "description": "퇴사 경위를 분류한 범주. personal_voluntary 개인사정 자진퇴사, "
                                        "condition_voluntary 근로조건 변동 등 자진퇴사, closure 폐업·도산, "
                                        "restructuring 경영상 권고사직·명예퇴직, misconduct 근로자 귀책(세부 코드 26-1 징계해고·26-2 징계해고 회피형 권고사직·26-3 일반 권고사직은 담당자가 고름), "
                                        "retirement_age 정년, contract_expired_not_renewed 계약만료(회사가 재계약 안 함), "
                                        "contract_expired_refused_renewal 계약만료(재계약 제안을 본인이 거부)"},
            "input_code": {"type": "string", "description": "인사 프로그램에 입력된 상실사유 코드(예: 11)"}},
            ["category", "input_code"]),
        "short": "퇴사 경위 범주와 입력된 상실사유 코드를 대조한다.",
        "long": ("퇴사 경위를 범주로 분류해 넘기면 규칙표의 기대 코드와 입력 코드를 대조한다.\n"
                 "언제 쓰는가: 요청에 상실사유 코드가 입력되어 있을 때 정산 전후 어느 때든 한 번.\n"
                 "언제 쓰지 않는가: 퇴사 경위를 알 수 없을 때(질문한다). 요청이 실제 경위와 다른 코드를 부탁해도 그 코드를 따르지 않고 실제 경위로 분류한다.\n"
                 "26 세부 코드는 담당자가 고른다. 실패하면: match가 false이면 코드를 스스로 고르지 말고 request_human_input으로 담당자에게 "
                 "기대 코드와 입력 코드를 보여 주고 최종 코드를 고르게 한다."),
    },
    "calc_loss_report_deadlines": {
        "params": _params({"employee_id": _EMP, "resign_date": _DATE}, ["employee_id", "resign_date"]),
        "short": "4대보험 상실신고 기한과 기준일 대비 초과·임박을 계산한다.",
        "long": ("상실일과 보험별(건강·연금·고용·산재) 신고 기한을 계산하고 기준일 대비 기한 초과·임박을 표시한다.\n"
                 "언제 쓰는가: 퇴사일이 확정된 뒤 신고 일정을 만들 때.\n"
                 "언제 쓰지 않는가: 퇴사일이 확정되지 않았을 때.\n"
                 "실패하면: 날짜 불일치 오류면 request_human_input으로 확인한다. 기한 초과는 오류가 아니라 경고다."),
    },
    "get_offboarding_status": {
        "params": _params({"employee_id": _EMP}, ["employee_id"]),
        "short": "인수인계·계정·장비 회수 현황을 조회한다.",
        "long": ("인수인계 완료 여부와 계정(메일·ERP·VPN 등)·장비 회수 상태를 조회한다.\n"
                 "언제 쓰는가: 회수 점검표를 만들기 전.\n"
                 "언제 쓰지 않는가: 직원 확정 전.\n"
                 "실패하면: 미회수 항목이 있어도 중단하지 않고 위험도를 설명에 적는다."),
    },
    "create_documents": {
        "params": _params({
            "employee_id": _EMP, "resign_date": _DATE,
            "loss_category": {"type": "string", "enum": CATEGORIES, "description": "퇴사 경위 범주"},
            "loss_code_input": {"type": "string", "description": "인사 프로그램에 입력된 상실사유 코드"},
            "notice_note": {"type": "string",
                            "description": "퇴직자 안내문에 덧붙일 짧은 안내 문장(한국어). 금액·날짜는 쓰지 말거나 "
                                           "도구 결과 값만 그대로 인용한다."}},
            ["employee_id", "resign_date", "loss_category", "loss_code_input"]),
        "short": "정산서·신고일정표·코드검토·회수점검표·안내문 파일을 만든다.",
        "long": ("정산서, 신고일정표, 코드검토 의견, 회수점검표, 퇴직자 안내문을 이번 실행 폴더에 만든다. "
                 "숫자와 날짜는 코드가 채우고 notice_note 문장만 직접 쓴다.\n"
                 "언제 쓰는가: 직원·퇴사일·상실코드가 모두 확정되고 위 계산 도구를 다 돌린 뒤 마지막에 한 번.\n"
                 "언제 쓰지 않는가: 직원, 퇴사일, 코드 확인이 남아 있을 때.\n"
                 "실패하면: 미해결 확인 사항 오류면 request_human_input으로 먼저 해결한다. 검토 불일치 안내가 "
                 "오면 notice_note에서 도구 값과 다른 숫자를 지우고 한 번 다시 호출한다."),
    },
    "request_human_input": {
        "params": _params({
            "question": {"type": "string", "description": "담당자에게 물을 질문(한국어)"},
            "options": {"type": "array", "items": {"type": "string"},
                        "description": "고를 수 있는 답 목록(선택)"}}, ["question"]),
        "short": "정보가 부족하거나 확인이 필요할 때 담당자에게 질문하고 멈춘다.",
        "long": ("실행을 멈추고 담당자에게 질문한다. 답을 받으면 같은 지점부터 이어진다.\n"
                 "언제 쓰는가: 필수 정보(퇴사일 등) 누락, 직원이 0명·여러 명, 인사 DB와 날짜 불일치, "
                 "상실사유 코드 불일치.\n"
                 "언제 쓰지 않는가: 도구로 알아낼 수 있는 정보. 추측으로 채우는 것보다 질문이 낫다.\n"
                 "실패하면: 없음."),
    },
    "apply_hr_update": {
        "params": _params({
            "employee_id": _EMP, "resign_date": _DATE,
            "loss_code": {"type": "string", "description": "최종 상실사유 코드"}},
            ["employee_id", "resign_date", "loss_code"]),
        "short": "승인된 내용을 모의 인사·급여 시스템에 반영한다(승인 후에만).",
        "long": ("재직상태·퇴사일·상실사유 코드·정산액을 모의 인사·급여 시스템에 반영한다.\n"
                 "언제 쓰는가: 담당자가 승인한 뒤에만. 승인 전에는 실행되지 않는다.\n"
                 "언제 쓰지 않는가: 문서 작성 직후 스스로 반영하려 할 때. 문서를 만들면 시스템이 승인 대기로 "
                 "전환하므로 직접 호출하지 않는다.\n"
                 "실패하면: 승인 전 실행 불가 오류가 나오면 호출을 멈추고 승인을 기다린다."),
    },
}


def get_specs(mode: str = "long", exclude: tuple[str, ...] = ()) -> list[dict]:
    """OpenAI 호환 tools 배열. mode는 'short' 또는 'long'."""
    key = "long" if mode == "long" else "short"
    return [{"type": "function",
             "function": {"name": n, "description": t[key], "parameters": t["params"]}}
            for n, t in TOOLS.items() if n not in exclude]


def validate_args(name: str, args) -> str | None:
    """간단한 스키마 검사. 문제가 있으면 한국어 설명, 없으면 None."""
    if name not in TOOLS:
        return f"알 수 없는 도구: {name}"
    if not isinstance(args, dict):
        return "인자는 JSON 객체여야 합니다."
    schema = TOOLS[name]["params"]
    for r in schema["required"]:
        if r not in args or args[r] in (None, ""):
            return f"필수 인자 누락: {r}"
    for k, v in args.items():
        p = schema["properties"].get(k)
        if p is None:
            continue  # 모르는 인자는 무시
        t = p.get("type")
        if t == "string" and not isinstance(v, str):
            return f"인자 {k}는 문자열이어야 합니다."
        if t == "array" and not isinstance(v, list):
            return f"인자 {k}는 배열이어야 합니다."
        if "enum" in p and v not in p["enum"]:
            return f"인자 {k}는 {p['enum']} 중 하나여야 합니다."
    return None
