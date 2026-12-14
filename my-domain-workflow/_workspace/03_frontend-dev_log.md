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

## 배치·코드 설명·초기화 수정 (리더 지시, ?v=20261214c)
- 실행 상세를 2열로 바꿈. 메인: 요청 문장·상태·경고, 질문·승인 패널, 상실사유 코드 검토, 변경 값 표, 결과 문서, 반영 결과. 사이드(좁은 화면에선 아래): 수치(시간·토큰·비용·호출), 단계 막대, 실행 로그(기본 접힘), 연결 설정 버튼(상세 화면에서는 상단 버튼을 숨김).
- preview.code_review·code_labels 사용(없으면 생략·코드만 표시, 기본 뜻 표는 PRD 7항 기준 보조). 값 고쳐서 승인은 기본 접힘, match=false 또는 needs_human이면 펼치고 edit_hint 강조.
- 실행 목록 아래 [데모 데이터 초기화](두 번 클릭, POST /api/demo/reset, cleared 건수 표시, 오류는 detail 표시).
- 미확인: code_review 필드 이름이 backend-dev 확정본과 같은지, 브라우저 동작.

## 원본 데이터 #/data (리더 지시, ?v=20261214d)
- 상단 메뉴 "원본 데이터", 탭 [직원 데이터]·[계산·법령 기준(읽기 전용)], 안내 한 줄, [데모 데이터 초기화](공용 함수, 두 번 클릭, cleared_overrides 표시).
- 직원 표: 사번·이름 열 고정, 수정됨(modified_fields)·추가 표시, 반영 상태 열, [수정]은 행 아래 폼(schema 기반), [직원 추가], 삭제 없음. 오류 detail은 폼 옆에 표시.
- 기준 표: 항목|기준|근거|확인 상태, "미확인" 포함 시 빨간 강조.
- 가정(백엔드 확정 전, 함수에 모아 둠): schema는 배열 또는 {fields:[{key|path|name, label, type, options}]}, employees는 배열 또는 {employees:[]}, 행에 modified_fields(키 배열)·added, 반영 상태는 hr 객체, 저장은 PUT·추가는 POST /api/data/employees 본문 {employee_id, fields:{키:값}}, rules는 배열 또는 {rules:[]}와 키 item/rule/basis/status. 점 경로(leave.granted 등)는 getPath로 읽되 저장 때는 평평한 키로 보냄.
- 미확인: 위 가정 전부, 브라우저 동작.
- (갱신) 백엔드 확정 모양(api-contract.md 「원본 데이터 API」)에 맞춰 #/data 재작성: values·modified_fields·original·added·hr_state 사용, 수정은 PUT /api/data/employees/{id} {values:{바뀐 키만}}, 추가는 POST {employee_id, values}, wages·items는 행 추가·삭제 편집기, rules는 tables·columns대로 그리고 status "미확인" 강조. 앞의 가정 목록은 무효.

## 수정 3건 (?v=20261214e)
- 변경 값 표의 금액 항목(정산액 등)을 "18,322,063원" 형식으로, 원본 데이터 표의 금액 칸(임금·상여·DC 등)도 천 단위 쉼표와 "원".
- 질문 패널 선택지가 코드면 "23 경영상 필요…"처럼 뜻 표시(전송 값은 코드 그대로).
- code_review.corrected가 true면 "인사 프로그램 입력값 → 바로잡은 코드" 줄을 주의 색으로 표시(program_code·program_label·corrected, 없으면 생략).

## 디자인 정리 (?v=20261214g)
- 이름 "Offboarding agent"(부제 퇴사 처리 에이전트, 진녹색 "O" 로고), labor-guide-rag 계열 색·글자 크기·카드(12px, 테두리만)·상단 바(56px sticky 반투명)로 style.css 전면 교체. 연결 상태는 초록 점 칩.
- 실행 로그 표를 단계 카드 목록으로 변경(1줄 순번·종류·이름·시간, 이유 3줄 clamp+펼치기, 결과 요약 작은 글씨, 클릭 시 입력·출력). 실패·주의 단계 강조 유지.
- 상세 2열 1.5fr:1fr(사이드 최소 360px), 1000px 이하 1열. 주 버튼만 brand 채움, 반려는 주황 글자·테두리, 초기화는 secondary.
- 기능·API 호출·요소 id는 그대로.
