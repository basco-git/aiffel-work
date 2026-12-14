# 03 frontend-dev 진행 기록 (2026-12-14)

## 만든 파일
- app/static/index.html, app.js, style.css (css·js에 ?v=20261214a)

## 화면별 작업
- 상단: 서비스 이름, /api/health로 서버·모델 표시(실패 시 오류 문구), 「연결 설정」 모달(서버·주소·키·모델명·도구 설명·검토 단계). 주소·모델명·옵션만 localStorage(`offboarding.settings.v1`), 키는 변수에만. http는 localhost·127.0.0.1만 허용. 키가 비면 "서버 기본값 사용" 표시. POST /api/runs의 settings로 전송.
- 새 요청(#/new): /api/examples 카드 → 입력란 채움, 기준일 기본 2026-12-14, [실행] → POST /api/runs → #/runs/<id>.
- 실행 상세(#/runs/<id>): 2초 폴링(done/rejected/failed/limit_exceeded면 중지, 응답이 같으면 다시 그리지 않아 입력 중 내용 유지). 상태 배지·요약·경고, 질문 패널(선택지·자유 입력), 승인 패널(변경 값 표·경고·문서 링크·승인·반려 사유), 이어하기, 단계별 소요 막대(최대값 "병목"), 실행 로그 표(행 클릭 시 입력·출력 JSON), 결과 문서 마크다운 렌더(제목·표·목록·굵게·코드, 모든 텍스트 이스케이프), done이면 GET /api/hr/<employee_id>.
- 실행 목록(#/runs): 시작 시각|제목|상태|시간|토큰|비용|LLM 호출, 행 클릭 시 상세.
- 모든 fetch 실패는 화면에 오류 문구로 표시.

## 약속 문서와 다르게 가정한 부분
- pending.preview.changes 모양이 문서에 없음: `{항목: 값}` 또는 `{항목: {before|current|현재, after|반영 후}}` 둘 다 처리(앞은 현재 "-").
- 승인 시 edits는 보내지 않음(decision, comment만).
- employee_id는 pending.preview.employee_id, 없으면 마지막 apply_hr_update 단계의 input.employee_id.
- GET /api/hr/{id} 응답은 평평한 객체로 보고 키-값 표로 표시(중첩은 JSON).
- 결과 요약은 step.output의 error.message, message, 없으면 JSON 앞 90자.
- 오류 응답은 FastAPI 형식 `{detail}`이라고 가정.

## 확인 못 한 부분
- node --check 문법 검사만 통과. 브라우저 동작·모바일 배치·실제 API 연동은 미확인.

## 추가 수정 (리더 지시, ?v=20261214b)
- STATUS_LABEL에 applying("반영 중") 추가, 종료 상태가 아니므로 계속 폴링.
- 승인 패널 「값 고쳐서 승인」: 상실사유 코드 선택(11~42)·퇴사일 입력, 기본값은 changes의 "상실사유 코드"·"퇴사일" after 값(항목 이름은 약속 문서 예시 기준 가정). 바뀐 값만 edits(loss_code, resign_date)로 전송. 승인 뒤 waiting_approval로 새 응답이 오면 재계산 안내 표시. 400 등 오류는 detail 그대로 표시.
- 실행 로그에서 answer_conflict·rebuild_after_edit·limit_exceeded·llm_error 단계 행을 주의 색으로 표시.
- run.error는 상단 경고 목록으로 표시(태그 그대로).
- 미확인: 브라우저 실제 동작, "퇴사일" 항목 이름이 백엔드와 같은지.
