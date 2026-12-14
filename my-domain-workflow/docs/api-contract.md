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
- 오류 응답은 FastAPI 기본 `{"detail": "한국어 메시지"}`.
- 실행 로그 `steps[].output`의 짧은 설명은 `output.message`(한국어 한 줄)로 둔다.

## 도구 목록 (PRD 4절)

`find_employee`, `calc_leave_payout`, `calc_retirement`, `check_loss_code`, `calc_loss_report_deadlines`, `get_offboarding_status`, `create_documents`, `request_human_input`, `apply_hr_update`(승인 후에만)

- 모든 계산은 `.claude/skills/hr-offboarding-rules`의 규칙을 따른다.
- 도구 결과는 항상 `{ "ok": bool, "data"?: {}, "error"?: {"code", "message"} }` 형태다.
