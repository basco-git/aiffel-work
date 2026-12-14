---
name: offboarding-dev-orchestrator
description: "퇴사 처리 에이전트(offboarding-agent) 개발팀(labor-verifier, backend-dev, frontend-dev, qa-inspector)의 협업을 조율한다. '퇴사 처리 에이전트 만들어줘', '구현 시작', '개발팀 돌려줘', '백엔드·화면 구현' 요청에 사용하며, 수정, 부분 재실행, 업데이트, 보완, 다시 실행, '화면만 다시', '계산 도구만 다시', '이전 결과를 바탕으로 개선', 'QA 다시' 같은 후속 작업에도 사용한다. 배포·평가 실행·제출 정리만 할 때는 쓰지 않는다."
---

# 퇴사 처리 에이전트 개발 오케스트레이터

> 이 팀은 **개발 층**이다. 서비스 안에서 도는 에이전트(Gemini·vLLM + 도구 9개)와 다르다. README에서 두 층을 구분해 설명한다.

## 실행 모드: 혼합

| 단계 | 실행 모드 | 선택 이유 |
|---|---|---|
| 1. 기준 검증 | 서브에이전트 위임(labor-verifier 1회) | 원문 대조 결과만 받으면 된다 |
| 2. 구현 | 지속형 에이전트 협업(backend-dev, frontend-dev, qa-inspector) | 구현 → 검사 → 수정을 같은 맥락으로 반복해야 한다 |
| 3. 통합 확인 | 리더(메인)가 직접 | 서버를 띄워 실제 LLM으로 시나리오 1-2개 확인 |

워크플로 조율은 쓰지 않는다. 평가 실행은 LLM 무료 한도에 묶여 병렬화 이득이 없으므로 `eval/run_eval.py` 스크립트로 돌린다.

## 에이전트 구성

| 이름 | `subagent_type` | 역할 | 스킬 | 산출물 |
|---|---|---|---|---|
| (단발) | labor-verifier | 원문 대조·정답 손계산 | hr-offboarding-rules | `docs/legal-check.md`, `_workspace/01_labor-verifier_answers.md` |
| backend | backend-dev | API·루프·도구·데이터·테스트 | hr-offboarding-rules, offboarding-agent-build | `app/`, `data/`, `tests/`, `eval/`, `_workspace/02_backend-dev_log.md` |
| frontend | frontend-dev | 정적 화면 | (정의 파일) | `app/static/`, `_workspace/03_frontend-dev_log.md` |
| qa | qa-inspector | 관점별 검사 | hr-offboarding-rules | `_workspace/04_qa-inspector_report.md` |

모델은 모두 sonnet이다(이유는 각 정의 파일 주석). 리더(메인 세션)가 설계 판단과 최종 확인을 맡는다.

## 작업 절차

### 0단계: 기존 작업 확인
- `_workspace/`가 없으면 처음부터 실행한다.
- 있고 일부 수정 요청이면 해당 담당만 다시 부르고, 이전 산출물 경로를 프롬프트에 넣는다.
- 있고 처음부터 다시 하라는 요청이면 `_workspace/`를 `_workspace_YYYYMMDD_HHMM/`으로 옮긴 뒤 시작한다.

### 1단계: 기준 검증 (서브에이전트)
**실행 모드:** 서브에이전트 위임
- `Agent(subagent_type: "labor-verifier", run_in_background: true, prompt: 대조할 기준·출력 경로)`
- 2단계와 동시에 시작한다. 결과가 규칙과 다르면 리더가 `hr-offboarding-rules`를 고치고 backend에 알린다.

### 2단계: 구현 (지속형)
**실행 모드:** 지속형 에이전트 협업
1. 한 메시지에서 `Agent(name: "backend", subagent_type: "backend-dev")`, `Agent(name: "frontend", subagent_type: "frontend-dev")`를 병렬 실행한다. qa는 backend의 첫 모듈(계산 도구) 완료 보고 뒤 `Agent(name: "qa", subagent_type: "qa-inspector")`로 실행한다.
2. backend 순서: 계산 함수+테스트 → 데이터 → 도구 레지스트리 → LLM 클라이언트 → 루프·상태 → API → 평가 스크립트.
3. qa가 실패를 보고하면 해당 담당에게 `SendMessage`로 전달하고, 고친 항목만 qa가 다시 검사한다.
4. **재검사는 haiku로 한다:** `Agent(subagent_type: "qa-inspector", model: "haiku", prompt: "재검사: python scripts/qa_check.py 실행, 출력 원문과 종료 코드만 보고")`. 기계적 항목은 스크립트 종료 코드로 판정하고, 추론이 필요한 항목이 남았으면 sonnet으로 다시 부른다.

### 3단계: 산출물 동결
- backend·frontend가 완료를 보고하고 qa 실패 항목이 0이면 `_workspace/freeze_build.sha`에 `app/` 해시를 기록한다. 이후 수정은 리더에게 알린 뒤에만 한다.

### 4단계: 통합 확인 (리더)
- 서버를 띄워 Gemini로 S1(정상)과 S8(동명이인 멈춤)을 실제로 돌려 본다. 결과는 사용자에게 화면과 함께 보고한다.
- **완료는 증거로 확인한다.** 담당의 "했다" 보고와 평가의 "통과"는 결과물이 아니다. 화면을 바꿨으면 리더가 브라우저로 열어 본다(담당은 대부분 `node --check`까지만 한다). 평가가 통과여도 사람이 승인 근거로 보는 값(원래 입력 코드, 멈춘 이유 문장)이 화면에 맞게 나오는지 대표 시나리오 1-2개로 본다. 이유: 2026-12-14에 F5(원래 입력 코드 덮어쓰기)는 평가가 통과로 셌고 리더가 화면에서 찾았다.
- haiku 재검사가 실패를 보고하면 리더가 "코드 결함"인지 "검사 기대가 낡음(일부러 바꾼 동작)"인지 먼저 가른다. 낡은 기대면 검사를 새 동작에 맞게 고치고 고친 이유를 주석에 남긴다. haiku에게 이 판정을 맡기지 않는다(판단이 필요한 일이라서).

## 데이터 전달
- 공통 기준: `PRD.md`, `docs/api-contract.md`, `docs/eval-scenarios.md`, 스킬 두 개
- 단계 결과: `_workspace/{번호}_{담당}_{산출물}.md`

## 오류 처리

| 상황 | 대응 |
|---|---|
| 담당이 응답 없음 | `SendMessage`로 상태 확인 후 재지시, 그래도 실패면 같은 유형을 새 이름(예: backend-b)으로 실행하고 진행 기록 경로를 넘긴다 |
| 사용량 한도·인증·권한 거부 | 재시도하지 않는다. 부분 산출물을 직접 열어 진행 지점을 확인하고 `_workspace/`에 누락을 기록해 사용자에게 보고 |
| 절반 넘게 실패 | 사용자에게 알리고 계속할지 확인 |
| `Agent type '…' not found` (정의 파일을 만든 직후에는 등록이 몇 분 늦을 수 있음. 2026-12-14에는 약 3분 뒤 등록됨) | 기다릴 수 없으면 `subagent_type: "general-purpose"`, `model: "sonnet"`으로 실행하고 프롬프트 첫 줄에 "역할 정의는 `.claude/agents/{name}.md`, 먼저 읽고 따르라"를 넣는다. 등록 알림 뒤에는 원래 유형 이름으로 부른다 |
| 기준 충돌(원문 vs 규칙) | 지우지 않고 `docs/legal-check.md`에 나란히 기록, 리더가 결정 |

## 테스트 시나리오

### 정상 흐름
1. "퇴사 처리 에이전트 구현 시작" 요청 → labor-verifier 1회, backend·frontend 실행, qa는 계산 모듈 뒤 합류.
2. qa 실패 항목을 담당이 고치고 재검사 통과 → 동결.
3. 예상 결과: `uvicorn app.main:app`으로 서버가 뜨고 S1이 승인 대기까지 진행된다.

### 오류 흐름
1. LLM 무료 한도(429)로 통합 확인이 멈춘다.
2. 재시도 규칙대로 대기 후 재시도, 계속 실패하면 `paused` 상태를 확인하고 vLLM 설정으로 바꿔 다시 확인한다.
3. 보고서에 "Gemini 한도로 통합 확인 일부를 vLLM으로 대체"라고 적는다.
