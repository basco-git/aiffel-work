# API 약속 (백엔드 ↔ 화면)

> 백엔드(`backend-dev`)와 화면(`frontend-dev`)이 동시에 작업하기 위한 약속이다. 바꿀 때는 이 문서를 먼저 고치고 리더에게 알린다. `qa-inspector`는 실제 응답을 이 문서와 대조한다.

## 폴더 구조

```
app/
  main.py          FastAPI 진입점, 정적 파일(app/static) 제공
  config.py        환경변수, 한도(최대 반복·토큰·시간·하루 실행 수)
  llm.py           OpenAI 호환 클라이언트(Gemini·vLLM 공용), 재시도 규칙, 토큰·비용 기록
  agent.py         에이전트 루프(계획→도구→관찰→다음 행동), 대기·재개
  store.py         SQLite: runs, steps, hr_changes
  tools/
    schemas.py     도구 입력·출력 스키마와 설명(짧은판/자세한판 두 벌)
    hr_data.py     가상 직원 데이터(data/employees.json)와 모의 인사·급여 시스템
    calc.py        계산 함수(LLM 없이 결정적으로 동작)
    documents.py   결과 문서 생성(runs/<run_id>/)
    registry.py    도구 실행, 스키마 검사, 위험 도구 차단, 같은 호출 반복 차단
  static/          index.html, app.js, style.css (빌드 도구 없음)
data/employees.json
eval/scenarios.json, eval/run_eval.py
tests/
```

## 실행 상태(status)

`running` → (`waiting_input` | `waiting_approval` | `paused`) → `running` … → `done` | `rejected` | `failed` | `limit_exceeded`

- `waiting_input`: 정보 누락·동명이인·날짜 불일치·상실코드 불일치로 사람에게 질문
- `waiting_approval`: 최종 승인 대기(이때만 `apply_hr_update`가 실행 가능)
- `paused`: LLM 일시 오류로 멈춤. 재개 가능

## 엔드포인트

| 메서드·경로 | 요청 | 응답 |
|---|---|---|
| `GET /api/health` | - | `{ok, provider, model}` |
| `GET /api/examples` | - | `[{id, title, request_text}]` 시연용 예시 요청 |
| `POST /api/runs` | `{request_text, ref_date?, settings?}` | `{run_id}` (백그라운드 실행 시작) |
| `GET /api/runs` | - | `[{run_id, created_at, status, title, duration_ms, tokens, cost_usd, llm_calls}]` |
| `GET /api/runs/{id}` | - | 아래 「실행 상세」 |
| `POST /api/runs/{id}/answer` | `{answer}` | `{ok}` 질문에 답하고 재개 |
| `POST /api/runs/{id}/approve` | `{decision: "approve"\|"reject", edits?, comment?}` | `{ok}` |
| `POST /api/runs/{id}/resume` | - | `{ok}` paused 재개 |
| `GET /api/runs/{id}/files/{name}` | - | 결과 문서 원문(text/markdown) |
| `POST /api/demo/reset` | - | `{ok, cleared, cleared_overrides}` 반영 기록(hr_changes)과 원본 데이터 수정·추가(employee_overrides) 초기화(데모용) |
| `GET /api/data/schema` | - | `{id_field, fields[]}` 입력칸 정의 |
| `GET /api/data/employees` | - | `[row]` 직원 목록(원본+덧씌우기) |
| `PUT /api/data/employees/{id}` | `{values: {키: 값}}` 일부 필드 | `row` (404 없는 직원, 400 검증 실패) |
| `POST /api/data/employees` | `{employee_id, values}` | `row` (409 사번 중복, 400 검증 실패). 삭제 API는 없음 |
| `GET /api/data/rules` | - | `{basis_note, tables[]}` 읽기 전용 기준표 |
| `GET /api/hr/{employee_id}` | - | 모의 인사·급여 시스템의 현재 값(반영 전후 확인용) |

`settings` (모두 선택):
```json
{ "provider": "gemini|vllm|custom", "base_url": "https://…/v1", "api_key": "…", "model": "…",
  "tool_desc": "short|long", "review": true }
```
- `api_key`는 메모리에만 두고 DB·로그·응답에 절대 넣지 않는다. 비우면 서버 `.env` 값을 쓴다.
- 원격 `base_url`은 https만 허용(localhost만 http 허용).

## 실행 상세 `GET /api/runs/{id}`

```json
{
  "run": {"run_id": "…", "status": "waiting_approval", "request_text": "…", "ref_date": "2026-12-14",
          "settings": {"provider": "gemini", "model": "…", "tool_desc": "long", "review": true},
          "created_at": "…", "duration_ms": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0,
          "llm_calls": 0, "error": null},
  "steps": [
    {"idx": 1, "kind": "llm|tool|human|system", "name": "find_employee",
     "reason": "LLM이 밝힌 호출 이유", "input": {}, "output": {}, "ok": true,
     "started_at": "…", "duration_ms": 12, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
  ],
  "pending": {"type": "question|approval", "message": "…", "options": ["…"],
              "preview": {"employee_id": "…", "changes": {}, "warnings": ["…"]}},
  "documents": [{"name": "settlement.md", "title": "퇴사 정산서"}],
  "warnings": ["건강보험 상실신고 기한 초과(2026-11-03)"]
}
```

### 세부 모양 (2026-12-14 추가)

- `pending.preview.changes`: `{"항목 한글 이름": {"before": 값, "after": 값}}` 한 가지로만 쓴다. 예: `{"재직상태": {"before": "재직", "after": "퇴사"}, "상실사유 코드": {"before": "11", "after": "23"}}`
- `pending.preview.employee_id`는 승인 대기 때 반드시 넣는다. `done` 뒤에도 화면이 반영 결과를 찾을 수 있게 `run.employee_id`에도 넣는다.
- `GET /api/hr/{employee_id}`: 평평한 객체 `{"사번": …, "이름": …, "재직상태": …, "퇴사일": …, "상실사유 코드": …, "정산액": …}`.
- (백엔드 추가, 2026-12-14) `run.cost_note`: 모델 단가를 모르면 `"단가 미설정"`(cost_usd는 0). 값이 있으면 빈 문자열.
- (백엔드 추가) `GET /api/runs` 항목의 `tokens`는 입력+출력 합계. 서버 재시작으로 중단된 실행은 `paused`(error에 안내)로 바뀌어 `resume`으로 이어진다.
- (백엔드 추가) 하루 실행 한도 초과는 HTTP 429, 상태가 맞지 않는 `answer/approve/resume`은 409, 잘못된 입력은 400(모두 `{"detail": 한국어}`).
- (백엔드 추가) 상태 `applying`(승인 반영 중, 잠깐만 존재)이 있다. 승인은 한 번만 가능하고 중복 요청은 409.
- (백엔드 추가) `approve`의 `edits`는 `loss_code`(11,12,22,23,26-1,26-2,26-3,31,32,41,42) 또는 `resign_date`(YYYY-MM-DD)만 허용, 틀리면 400. 값이 실제로 바뀌면 바뀐 값으로 계산·문서를 다시 만들고 **반영하지 않은 채 `waiting_approval`로 돌아가 새 미리보기를 보여 준다**(다시 승인해야 반영). 값이 같으면 바로 반영.
- (백엔드 추가) `pending.preview`에 `code_review`와 `code_labels`가 있다(값을 고쳐 다시 만든 미리보기에도 동일).
  - `code_review`: `{"final_code","final_label"(코드 한글 뜻),"expected_code","expected_label","category_label"(퇴사 경위 한글),"match"(bool),"needs_human"(bool),"reason"(왜 이 코드인지/왜 확인이 필요한지 한 문장),"edit_hint"(고칠 필요 없으면 ""),"program_code"(요청·인사 프로그램에 원래 입력된 코드, 없으면 null),"program_label"(그 코드의 한글 뜻, 없으면 null),"corrected"(bool: program_code가 있고 final_code와 다름 = 담당자가 바로잡음)}`. `corrected`가 true이고 확정 코드가 경위에 맞으면 `reason`은 "인사 프로그램에 입력된 코드(11, 개인 사정으로 인한 자진퇴사)를 경위에 맞게 코드(23)로 바로잡았습니다. 반영 시 코드(23)로 바뀝니다." 형태. `needs_human`은 코드 확인이 필요했거나 확정 코드가 기대와 다를 때 true. 근로자 귀책은 `expected_code`가 `"26-1~26-3"`.
  - `code_labels`: `{"11": "개인 사정으로 인한 자진퇴사", ... }` 허용 코드 11,12,22,23,26-1,26-2,26-3,31,32,41,42 전부의 한글 뜻(41·42는 `"(원문 미확인)"`, 22는 `"폐업·도산(폐업 예정 포함)"`).
- (백엔드 추가) `POST /api/demo/reset`: 모의 인사 시스템의 반영 기록(hr_changes)만 지우고 `{"ok": true, "cleared": N}`. 실행 기록은 지우지 않는다. 승인 대기 실행이 있어도 동작(그 실행은 승인 시 before 값이 맞지 않으면 반영이 거부될 수 있음). 환경변수 `DEMO_RESET_ENABLED=0`이면 403 `{"detail": "데모 초기화가 꺼져 있습니다."}`. 응답에 `cleared_overrides`(원본 데이터 수정·추가 초기화 건수)도 있다.
### 「원본 데이터」 API (2026-12-14 추가)

원본 `data/employees.json`은 고치지 않는다. 수정·추가는 SQLite `employee_overrides`에 덧씌워지고, `find_employee`·계산 도구·승인 미리보기가 모두 **원본+덧씌우기** 값을 쓴다. `DEMO_RESET_ENABLED=0`이면 PUT·POST도 403(GET은 가능).

`GET /api/data/schema`:
```json
{"id_field": {"key": "employee_id", "label": "사번", "type": "text", "create_only": true, "required": true},
 "fields": [
  {"key": "name", "label": "이름", "type": "text", "required_on_create": true, "group": "기본"},
  {"key": "hire_date", "label": "입사일", "type": "date", "required_on_create": true, "group": "기본"},
  {"key": "hr_resign_date", "label": "인사 DB 퇴사예정일", "type": "date", "nullable": true, "group": "기본"},
  {"key": "monthly_ordinary_wage", "label": "월 통상임금(원)", "type": "int", "required_on_create": true, "group": "임금"},
  {"key": "wages_last_3m", "label": "최근 3개월 임금(월별 지급액·일수)", "type": "wages", "group": "임금"},
  {"key": "bonus_regular", "label": "상여 지급조건 명시·관례(평균임금 반영)", "type": "bool", "group": "임금"},
  {"key": "retirement_type", "label": "퇴직 제도", "type": "select", "options": ["퇴직금", "DB", "DC"], "group": "퇴직"},
  {"key": "accounts", "label": "계정 회수 상태", "type": "items", "item_options": ["회수완료", "미회수"], "group": "회수"},
  {"key": "report_health", "label": "건강보험 상실신고", "type": "select", "options": ["미신고", "신고완료"], "group": "신고"}
 ]}
```
- 위는 일부 예시이고 전체 키: `name, department, hire_date, hr_resign_date, monthly_ordinary_wage, wages_last_3m, bonus_12m, bonus_regular, prev_year_leave_pay, leave_granted, leave_used, retirement_type, dc_annual_wage_total, dc_paid, handover_done, accounts, equipment, report_health, report_pension, report_employment, report_industrial`. 키는 모두 평평한 한 단계 이름이다(`leave.granted` 같은 경로가 아님).
- `type`: `text`, `date`(YYYY-MM-DD, `nullable`이면 빈 값 허용), `int`(0 이상 정수), `bool`, `select`(`options`), `wages`, `items`.
- 중첩 값 편집: `wages`는 `[{"month": "2026-10", "amount": 4070000, "days": 31}, ...]`(month 문자열, amount 0 이상 정수, days 1 이상 정수), `items`는 `[{"name": "ERP", "status": "회수완료|미회수"}, ...]`(`item_options`가 상태 목록). 목록 전체를 통째로 보낸다.
- 수정할 수 없는 값(재직상태·상실코드·정산액)은 승인 반영(hr_changes)으로만 바뀌며 `hr_state`로 읽기만 한다.

`GET /api/data/employees` 한 행(`row`, PUT·POST 응답도 같은 모양):
```json
{"employee_id": "E001",
 "values": {"name": "박지훈", "department": "개발팀", "hire_date": "2023-06-01", "hr_resign_date": null,
            "monthly_ordinary_wage": 3135000, "leave_granted": 15, "leave_used": 5,
            "wages_last_3m": [{"month": "2026-10", "amount": 4070000, "days": 31}],
            "retirement_type": "퇴직금", "report_health": "미신고", "accounts": [{"name": "메일", "status": "회수완료"}]},
 "modified_fields": ["leave_used"],
 "original": {"leave_used": 10},
 "added": false,
 "hr_state": {"사번": "E001", "이름": "박지훈", "재직상태": "재직", "퇴사일": null, "상실사유 코드": null, "정산액": null}}
```
- `values`: 위 평평한 키 전체의 현재 값(원본+덧씌우기). `modified_fields`: 원본과 다른 키(원본과 같게 입력하면 사라짐). `original`: 수정된 키의 원본 값. `added`: 화면에서 새로 추가한 직원이면 true(이 경우 modified_fields는 빈 배열). `hr_state`: 모의 인사·급여 시스템 현재 값(퇴사 처리 반영 뒤 재직상태 "퇴사", 퇴사일, 상실사유 코드, 정산액).

`PUT /api/data/employees/{employee_id}` 본문: `{"values": {"leave_used": 5}}`(바꿀 키만). 응답: 갱신된 `row`.
`POST /api/data/employees` 본문: `{"employee_id": "E900", "values": {"name": "...", "hire_date": "2020-01-02", "monthly_ordinary_wage": 3135000, ...}}`. 사번은 영문·숫자·-·_ 2~20자, 필수 값은 schema의 `required_on_create`. 응답: 만들어진 `row`. 최근 3개월 임금(`wages_last_3m`)을 비우면 퇴직금 계산 도구가 "3개월 임금 자료가 없습니다" 오류를 돌려준다.
오류는 `{"detail": 한국어}`: 400 검증 실패(예: "입사일은 YYYY-MM-DD 형식이어야 합니다."), 404 없는 직원, 409 `이미 있는 사번입니다.`, 403 데모 기능 꺼짐.

`GET /api/data/rules`(읽기 전용, 화면이 `columns`로 표를 그린다):
```json
{"basis_note": "근거·확인 상태는 docs/legal-check.md … 기준입니다.",
 "tables": [
  {"id": "deadlines", "title": "4대보험 상실신고 기한",
   "columns": [{"key": "item", "label": "보험"}, {"key": "rule", "label": "기준"}, {"key": "basis", "label": "근거"}, {"key": "status", "label": "확인 상태"}],
   "rows": [{"item": "건강보험", "rule": "자격상실일부터 14일 이내(상실일 + 13일)", "basis": "국민건강보험법 제9·10조(14일). +13일 환산은 해석", "status": "14일 원문 일치, +13일 환산 원문 미확인"}]}]}
```
- 표 `id`: `loss_codes`(컬럼 code, label, category, risk, status), `category_map`(category, category_label, expected_code, status), `deadlines`(item, rule, basis, status), `formulas`(item, rule, basis, status). 각 표의 열은 그 표의 `columns`가 정한다.

- (백엔드 수정) `code_review.reason`의 조사를 "기대 코드(11)와 입력 코드(11)가"처럼 괄호 형태로 바꿨다.
- 오류 응답은 FastAPI 기본 `{"detail": "한국어 메시지"}`.
- 실행 로그 `steps[].output`의 짧은 설명은 `output.message`(한국어 한 줄)로 둔다.

## 도구 목록 (PRD 4절)

`find_employee`, `calc_leave_payout`, `calc_retirement`, `check_loss_code`, `calc_loss_report_deadlines`, `get_offboarding_status`, `create_documents`, `request_human_input`, `apply_hr_update`(승인 후에만)

- 모든 계산은 `.claude/skills/hr-offboarding-rules`의 규칙을 따른다.
- 도구 결과는 항상 `{ "ok": bool, "data"?: {}, "error"?: {"code", "message"} }` 형태다.

## 웹훅 트리거 (2026-12-14 추가)

- `POST /api/webhook/offboarding` 헤더 `X-Webhook-Secret`. 본문 `{event_id, event_type:"employee.resignation_registered", employee_id, resign_date, reason_category, program_loss_code?, note?}`
  - 200 `{run_id, duplicate:false, employee_id, request_text}` / 같은 event_id 재전송 200 `{run_id, duplicate:true}`
  - 503 비밀값 미설정, 401 비밀값 불일치, 400 형식 오류(한국어 `detail`), 429 하루 한도
- `POST /api/webhook/demo` (본문 없음): 고정 시연 이벤트(E006). 403 시연 꺼짐
- `GET /api/runs` 행과 `GET /api/runs/{id}`의 `run`에 `trigger`: `manual` | `webhook` | `webhook-demo`

