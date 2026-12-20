# 뉴스레터 작업 재개 메모

## 현재 상태 (2026-12-20 보완 마감)

- 사용자 승인 후 `RECOVERY_ENABLED=true`로 배포 완료. 정상 cron은 `40 23 * * *`(KST 08:40) 하나뿐.
- 활성화 버전: `cc677afc-3b08-4375-98f4-14122590b259`. 오늘 LIVE 발송 5건 이후 추가 발송하지 않았음.
- 추가 확인: 예약 실행 `50564093649`가 10:17 KST에 지연 생성되어 성공함.
  당일 artifact 복원·중복 발송 생략·완료 ping 성공을 실제 로그로 확인함. 영구 예약 누락으로 단정하지 말 것.
- 구현·배포·계정·Secret 등록과 실제 발행·Worker 읽기 전용 조회·watchdog HTTP 신호·별도 시험 이메일 수신을 확인함.
- Python 98개+Worker 30개=총 128개 자동 테스트 통과. 복구 POST는 모의 테스트로 검증했으며 실제 누락 운영 시험은 하지 않음.
- 상세 진행 과정·실수·수정·검증·회고는 [README의 보완 기록](README.md#예약-누락-보완-진행-과정-2026-12-20)에 정리함.
- 다음 확인: **12월 21일 KST** 07:30 실제 발행, 07:50·08:10 중복 생략, 08:40 Worker, 08:50/09:10 누락 알림 조건.
  다음 날 결과를 아직 확인한 것은 아니며 자동으로 확인할 후속 작업도 별도 예약하지 않았음.
- 별도 잔여: HF Daily Papers의 당일 HTTP 400 원인 확인, 사용자의 watchdog 초록색 확인,
  시험용 email-test 일시정지, 생성 화면 표시 기준 토큰 만료일 2027-03-20 전 갱신 확인.
- 중지: `watchdog/wrangler.jsonc`의 `RECOVERY_ENABLED`를 `"false"`로 변경해 재배포. 일일 제한 기록 삭제 금지.

아래는 진행 당시의 단계별 기록이며, 현재 상태는 위 내용이 우선합니다.

## 2026-12-20 추가: 예약 미시작 확인 및 외부 감시 구현

- 09:00 KST GitHub API 확인: newsletter 예약 실행 0건, 당일 artifact 0건.
  workflow active, Actions enabled, main의 07:30/07:50/08:10 cron은 전날 반영되어 있었음.
- 발행 코드가 실행된 뒤 실패한 상황이 아니라 예약 실행이 생성되지 않은 상황.
  GitHub 내부 미시작 원인은 확인되지 않았으며 키·웹훅 오류로 단정하지 않음.
  이후 10:17 KST 지연된 schedule 실행을 확인했으므로, 이 기록은 09:00 관측 시점의 상태임.
- `watchdog/`에 08:40 KST Cloudflare Worker·SQLite Durable Object 기반 일 1회 복구 구현.
  당일 LIVE 시도 0건만 대상. 실행 실패·취소·대기·불명확·조회 오류는 자동 재발송하지 않음.
- `notify_completion.py` 및 workflow 마지막 단계에 LIVE 완료 후 Healthchecks ping 추가.
  delivery check: 07:30 예정+100분 유예(09:10 이메일), watchdog check: 08:40+10분(08:50 이메일).
- 상세 설정·검증·중지 방법: [watchdog/README.md](watchdog/README.md).
- 초기 구현 당시에는 계정이 없었으나, 아래 진행 상황처럼 계정·Secret 등록 및 관찰 모드 배포까지 진행함.
  Worker 기본 `RECOVERY_ENABLED=false`. 실제 복구와 수신 검증 전까지 운영 완료로 표현하지 말 것.
- 검증: Python 3.12 자동 테스트 98개, Worker 모의 테스트 23개 통과.
  `wrangler deploy --dry-run`, workflow YAML 파싱·완료 신호 단계 순서 검사 통과.
  기본 시스템 Python에는 의존성이 없어 최초 테스트가 import 실패했으나,
  `uv run --python 3.12 --with-requirements newsletter/requirements.txt python -m unittest discover -s newsletter -v`로 검증 완료.

### 계정 연동 진행 상황 (12월 20일 추가)

- Healthchecks delivery/watchdog 체크 생성, 사용자 화면에서 cron·유예 시간 및 이메일 integration 연결 확인.
  실제 이메일 알림 수신 시험은 아직 미확인.
- GitHub `NEWSLETTER_HEALTHCHECK_URL` Secret 등록 확인(값은 조회하지 않음).
- Cloudflare 로그인·이메일 인증·Workers 초기 설정 완료.
- `labor-newsletter-watchdog` 관찰 모드 배포 성공. cron `40 23 * * *`(KST 08:40),
  `RECOVERY_ENABLED=false`, 버전 `a5183957-fd4e-4223-b4cb-b8fe83260d8d`.
- Worker Secrets `WATCHDOG_HEALTHCHECK_URL`·`GITHUB_TOKEN` 등록 및 새 버전 배포 확인.
  2026-12-20 09:57 KST 최신 버전 `1b2553d9-da10-429f-96e3-392d62152be9`.
  Secret 이름만 조회했으며 값·토큰 실제 권한·Ping URL 유효성은 아직 실행 검증하지 않음.
- 사용자 승인 후 최초 보완 코드를 `52280e1`로 GitHub main에 반영함.
  후속 실제 발행·Worker 연동·이메일 시험은 아래 결과 참고.
  당시 자동 복구는 꺼져 있었으며 이후 사용자 승인으로 활성화함(맨 위 현재 상태 참고).

### 오늘 발행 복구 및 읽기 전용 Worker 시험

- 사용자 승인 후 LIVE 실행 `50562516562` 성공. 2026-12-20 10:01 KST 기사 5건 발송,
  완료 artifact의 `completed=true`, 전송 5건, 미확인 0건을 직접 확인함.
- 지연 예약 `50564093649`는 10:17:53 KST 생성·시작, 10:18 성공 완료.
  publish 로그에서 완료 기록 확인·중복 생략 및 completion ping 성공을 확인함.
- 완료 ping HTTP 성공 확인. 사용자가 Discord 실제 수신과 delivery check 초록색을 확인함.
- Hugging Face Daily Papers는 해당 실행에서 HTTP 400으로 건너뛰었으나 다른 소스로 52건 수집·5건 발행 성공.
  이 수집원 오류는 별도 원인 확인 대상으로 남김.
- 사용자 요청에 따라 뉴스 재발송 없는 실연동 시험 진행: `watchdog/scripts/verify-live.mjs` 추가.
  임시 cron은 30분 후 만료되는 내부 읽기 전용 경로만 사용하며 성공 후 정상 예약으로 복원함.
- 실연동 시험 중 저장소 API 끝의 `/`(GitHub 404)와 Cloudflare에서 지원되지 않는
  `redirect=error`(요청 전 TypeError) 문제를 발견해 수정함. `redirect=manual`로 자동 이동을 막고
  3xx를 실패로 처리함. 오류 코드만 기록하고 URL·토큰·원문 예외는 출력하지 않음.
- Node 모의 테스트뿐 아니라 실제 workerd·SQLite Durable Object를 이용한 Miniflare 테스트를 추가함.
  정상 조회·watchdog ping, 302 자동 이동 차단, 403에서 ping 차단을 검사. Worker 전체 30개 통과.
  수정 후 실제 Cloudflare 임시 cron에서 오늘 LIVE 실행 조회 및 watchdog ping HTTP 성공을 확인함.
  `verify:live`가 성공 로그를 확인하고 원래 KST 08:40 예약만 남도록 재배포 완료.
  임시 시험은 복구 POST를 호출하지 않았고, `RECOVERY_ENABLED=false` 유지.
- 사용자가 별도 `email-test`(1분+유예 1분)를 생성해 신호 1회 후 누락 알림 시험.
  `DOWN | email-test` 이메일이 스팸함이 아닌 일반 받은편지함에 도착한 것을 사용자 화면으로 확인함.
  실제 운영 체크에는 가짜 ping을 보내지 않았음. 시험 체크는 일시정지 권장.
- 당시 남은 확인 중 자동 복구 활성화 승인은 받아 배포함. 사용자의 watchdog 초록색과 다음 날 정상 08:40 예약 결과는 아직 미확인.
  실제 누락 상황의 자동 복구 POST는 실운영 시험하지 않았으며 모의 테스트로만 확인함.

아래는 12월 19일 작업 기록이며, 위 추가 사항이 우선합니다.

기록 기준: **2026-12-19 한국 시간**, 다음 작업 예정일: **2026-12-20**.

## 1. 현재 기준 코드

- 저장소: https://github.com/basco-git/aiffel-work
- 기준 브랜치와 폴더: **`main`의 `newsletter/`**.
- 실행 코드: `newsletter/newsletter.py`, 의존성: `newsletter/requirements.txt`.
- 정기 실행: `.github/workflows/newsletter.yml`.
- `newsletter_graph.py`는 호환 진입점이며, 최신 구현은 `newsletter.py`에 있음.
- 옛 로컬 작업 폴더 `news letter agent/`의 파일을 최신 코드라고 가정하지 말 것.
  재개 전 GitHub `main`과 현재 작업 브랜치·변경 사항을 확인하고, 다른 과제의 미커밋 작업은 건드리지 말 것.

## 2. 사용자와 정한 발행 형식

| 항목 | 최종 설정 |
|---|---|
| Discord 발신 이름 | **로동뉴우스** |
| 머리말 | **데일리 워크 & 세이프티 (Daily Work & Safety)** |
| 기사 구성 | 소스별 색·이모지, 오늘의 헤드라인 목록, 핵심 요약, 왜 중요한가요, 원문 링크·출처·발행일 |
| 사진 | **사용하지 않음**. 이미지 수집·기사 페이지의 이미지 조회도 제거함 |
| 핵심 요약 | 1~2문장, 공백 포함 최대 **140자** |
| 왜 중요한가요 | 1문장, 공백 포함 최대 **80자** |
| 검수 근거 | 받은 요약 원문을 별도 보존. 실제로 발행할 짧은 문장을 검수함 |
| 안전 모드 | `DRY_RUN`이 정확히 `0`일 때만 실제 발송. DRY_RUN도 LLM 요금은 발생함 |

## 3. 구현 완료

- RSS 3개와 HF Daily Papers·Federal Register 수집. 미국 노동부/NLRB 자료는 국내 자료가 아님을 명시함.
- 점수 없이 기사 비교: 40건씩 예선 최대 8건, 통합 본선 최대 5건.
- 기사마다 `Send`로 병렬 초안 작성. 원문 요약 100자 미만은 제외함.
- 한글 부족 시 한 번 한국어로 재작성함.
- headline/summary의 근거성, why의 새 사실 추가를 검수함. 번역·동등한 단위 변환은 허용함.
- 검수 탈락 시 문제점을 전달해 한 번 재작성·재검수하고, 또 탈락하면 제외함.
- `verified`만 Discord로 발행. 검수 통과 0건이면 안내 메시지를 보냄.
- 모든 수집 소스 실패는 정상적인 기사 없음과 구별해 실패로 처리함.

## 4. 예약 실행과 복구의 현재 상태

| 항목 | 상태 |
|---|---|
| 정기 워크플로 | 활성화, 기본 브랜치 `main` |
| 한국 시간 예약 | **07:30 / 07:50 / 08:10** |
| 수동 실행 | Actions → Labor newsletter → **Run workflow**, dry_run 기본 켜짐 |
| 실행 제한 | 각 실행 최대 20분 |
| 완료 기록 | `.state/delivery.json`, 날짜별 Actions artifact로 14일 보존 |
| 중복 방지 | 당일 완료 시 수집·LLM·발송 생략. 부분 성공 시 저장한 발행 계획의 미전송분만 재시도 |
| 오류 표시 | 발송 실패는 종료 코드 1로 Actions 실패 처리 |
| 불확실한 전송 | 타임아웃 등 수신 불명확 시 자동 재발송하지 않고 사람 확인을 기다림 |
| 기록 유실·손상·노후화 | 중복 방지를 위해 중단. 기록 출처도 같은 저장소·워크플로인지 확인함 |
| 수동 재시도 주의 | 기존 실행의 Re-run jobs 대신 **새 Run workflow**를 사용함 |
| 오늘 20시 일회성 예약 | 실행 기록이 생기지 않아 수동 발행으로 대체했고, 해당 워크플로는 비활성화함 |

**한계:** GitHub가 세 예약을 모두 시작하지 않으면 현재 복구 장치도 시작되지 않음.
아직 독립 외부 감시가 없으며, “매일 반드시 전달”을 보장한다고 설명하면 안 됨.

## 5. 실제로 확인한 결과

- [실제 발송](https://github.com/basco-git/aiffel-work/actions/runs/50482696893):
  12월 19일 20:39 KST, 123건 수집 → 5건 선정·검수 통과 → Discord 서버 전송 5건 성공.
  **사용자가 실제 수신도 확인함.** 당시 메시지에는 이후 제거한 사진과 이전 머리말이 포함되어 있었음.
- [보완 후 GitHub DRY_RUN](https://github.com/basco-git/aiffel-work/actions/runs/50485927423):
  검수 5건·실제 발송 0건, artifact 저장 성공. 실제 ZIP 파일을 읽어 완료 처리되지 않았음을 확인함.
- 최신 복원 shell 단계를 실제 저장 artifact에 대해 로컬에서 실행해 출처 검증·다운로드·복원을 확인함.
- 자동 테스트 **92개 통과**. Workflow YAML, shell/Python 문법, 예약 시간, 오래된 기록 차단도 검사함.
- **아직 확인하지 못한 것:** 보완 후 실제 정기 예약의 시작·발행·후속 예약 중복 생략까지의 운영 결과.
- 20시 예약이 시작되지 않은 정확한 GitHub 내부 원인은 확인되지 않음. 키·웹훅 오류로 단정하지 말 것.

## 6. 내일 가장 먼저 할 확인

1. Discord에서 07:30 이후 새 제목·사진 없는 짧은 뉴스가 왔는지 확인함.
2. GitHub Actions에서 `event=schedule` 실행이 생성됐는지 확인함.
3. 07:30 / 07:50 / 08:10 각각의 실제 시작 시각과 결론을 확인함.
4. 정상 발행일 때 실제 발송 건수와 당일 완료 artifact를 확인하고, 후속 실행은 중복 생략됐는지 확인함.
5. 미발행이면 **예약 미시작 / 실행 실패 / 기사 0건 안내 / 수신 불명확 보류 / 기록 문제**를 구별함.
6. 수신 불명확·기록 문제에서 확인 없이 재발송하거나 기록을 삭제하지 말 것.

확인용 명령:

```sh
gh run list --repo basco-git/aiffel-work --workflow newsletter.yml --limit 10
gh run view RUN_ID --repo basco-git/aiffel-work --log
```

## 7. 다음 개선 후보: Cloudflare Worker + Healthchecks

현재는 **방법·비용 검토까지만 진행했으며, 가입·배포·연동은 하지 않았음**.
사용자는 추가 비용 없이 가능한지 확인했으며, 내일 이어서 검토할 예정임.

구상:

1. Discord 전송 완료 후에만 Healthchecks로 성공 신호를 보냄. 정상적인 0건 안내도 완료로 보고, DRY_RUN은 성공 신호를 보내지 않음.
2. Cloudflare Worker가 한국 날짜 기준 완료 여부를 확인함.
3. 미발행이 확실하고 GitHub 작업도 진행 중이 아닐 때만 제한된 횟수로 GitHub 실행을 요청함.
4. 끝내 완료되지 않으면 뉴스용 Discord와 독립된 **이메일 경로로 알림**을 보냄.

설계 시 주의:

- Healthchecks 신호 전송만 실패했을 수도 있으므로, 신호 없음만 보고 뉴스를 무조건 재전송하지 말 것.
  기존 GitHub 완료 기록·진행 상태·수신 불명확 상태와 함께 판단해야 함.
- Cloudflare나 Healthchecks 조회 실패도 곧바로 미발송으로 단정하지 말 것.
- 감시 시각·유예 시간·재시도 횟수는 기존 07:30/07:50/08:10 예약 및 최대 20분 실행과 맞춰 정할 것.
- 외부 감시가 GitHub를 호출해도 GitHub 자체 장애를 대신 실행해 주는 것은 아님.
- 외부 성공 신호나 감시 서비스 자체가 실패하는 경우도 알 수 있도록 설계할 것.

무료 범위 확인(2026-12-19 공식 문서 기준):

- [Cloudflare Workers Free](https://developers.cloudflare.com/workers/platform/pricing/):
  하루 요청 10만 건, 호출당 CPU 10ms 등 제한. 가벼운 상태 확인·재실행 요청 용도로 설계할 것.
- [Healthchecks Hobbyist](https://healthchecks.io/pricing/): 월 $0, 작업 20개 감시, 작업당 로그 100개.
- 이메일 알림을 사용하고 유료 문자·전화, 유료 플랜은 사용하지 않는 방향을 검토함.
- **추가 감시 서비스 요금이 0원이어도 OpenAI 재실행 요금은 발생할 수 있음.**

착수 전 확인할 것:

- Cloudflare·Healthchecks 계정 준비 여부와 사용자 동의.
- Healthchecks의 성공 판정·시간대·읽기 API·이메일 알림 설정 방법.
- Cloudflare에는 필요 최소 권한의 GitHub 자격 증명만 저장할 것. 저장소 한 개에 한정한 Actions 읽기/실행 권한 범위를 확인할 것.
- Healthchecks ping URL/API 자격 증명도 비밀값임. 코드·README·채팅에 붙이지 말고 각 서비스의 Secrets로 저장할 것.
- 유료 플랜·결제·실제 배포·테스트 발송은 범위를 확인한 뒤 진행할 것.

## 8. 기록된 핵심 커밋

| 커밋 | 내용 |
|---|---|
| `30bc673` | `newsletter/`와 기본 자동 발행 코드 업로드 |
| `f87998a` | 이모지·사진 카드 도입(이후 사진 제거) |
| `b081904` | 발신 이름 `로동뉴우스` 설정 |
| `c55d613` | 새 머리말·사진 제거·짧은 요약 |
| `5f5dbad` | 보완 예약·영속 발송 기록·중복 방지·실패 종료 |
| `7af42c5` | 오래된 artifact 차단·복원 검사 보완 |

**재개 요청 예시:** “newsletter/NEXT_STEPS.md를 읽고, 오늘 예약 발행 결과부터 확인한 뒤 Cloudflare + Healthchecks 무료 감시 구성을 이어서 진행해 줘.”
