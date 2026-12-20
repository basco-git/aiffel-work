# 독립 뉴스레터 감시·복구

**현재 상태: 구현·테스트 및 사용자 승인에 따른 Cloudflare 자동 복구 활성화 완료.
실제 Worker의 GitHub 조회·watchdog 신호 HTTP 성공 및 별도 시험 체크의 이메일 수신 확인.
`RECOVERY_ENABLED=true`. 다음 날 08:40 정상 정기 예약 및 실제 누락 상황의 복구 POST 실운영 검증은 남아 있습니다.**

## 구성

| 경로 | 시각(KST) | 역할 |
| --- | --- | --- |
| GitHub Actions | 07:30 / 07:50 / 08:10 | 기존 발행·발송 기록 복원·중복 방지 |
| Cloudflare Worker | 08:40 | GitHub 예약 자체가 없으면 새 LIVE 실행 최대 1회 요청 |
| Healthchecks: delivery | 07:30 예정 + 유예 100분 | 09:10까지 완료 신호가 없으면 이메일 알림 |
| Healthchecks: watchdog | 08:40 예정 + 유예 10분 | 08:50까지 감시 실행 신호가 없으면 별도 이메일 알림 |

Worker는 완료 신호가 없다는 이유로 재발송하지 않습니다. GitHub 실행 이력을 별도로 확인합니다.
**당일 main의 실제 실행이 0건일 때만 복구**합니다. 성공·실패·취소·대기·진행 중·알 수 없는 실행이
하나라도 있으면 복구하지 않습니다. 명시적인 수동 `DRY_RUN |` 실행만 무시합니다.
실패 실행의 부분 발송 여부까지 외부에서 추정하지 않는 보수적인 첫 버전입니다.

복구 요청 전에 SQLite Durable Object의 단일 기록에 한국 날짜를 저장합니다.
중복 cron·동시 요청·POST 타임아웃에서도 당일 추가 POST를 하지 않습니다.
복구 요청 직전에 이력을 다시 확인하며, 그 사이 예약이 시작되는 경쟁 상태는 기존 workflow의
concurrency·발송 기록 검사가 최종 방어합니다. API 조회 실패·불완전한 페이지·설정 이상은 복구하지 않습니다.
오래 지연된 cron은 실행 시각이 08:40~08:59 범위를 벗어나면 요청하지 않습니다.

## 1. Healthchecks 준비 (사용자 계정 작업)

무료 Hobbyist 플랜을 사용하고, 아래 두 check에 **확인된 이메일 integration**을 연결합니다.

1. `newsletter-delivery`: Schedule `Cron`, `30 7 * * *`, Timezone `Asia/Seoul`, Grace Time **100분**.
2. `newsletter-watchdog`: Schedule `Cron`, `40 8 * * *`, Timezone `Asia/Seoul`, Grace Time **10분**.
3. 각 check의 알림을 활성화합니다. 예정 시각에 유예 시간을 더한 마감은 각각 **09:10 / 08:50 KST**입니다.
   별도의 '알림 예정 시각' 입력 칸은 없습니다.
   새 check가 `New`/정지 상태라면 모니터링 시작·재개 설정도 확인하세요.
4. 별도 `email-test` check를 Simple·Period 1분·Grace 1분으로 만들고 이메일을 연결합니다.
   **시험 check만** '지금 핑!'을 한 번 누른 뒤 2~3분 기다려 DOWN 이메일 수신을 확인하고 시험 check를 일시정지합니다.
   **발행 check의 성공 URL을 임의로 호출해 테스트하지 마세요. 미발행을 정상으로 숨길 수 있습니다.**

발행 check의 Ping URL은 GitHub 저장소 `Settings → Secrets and variables → Actions`에서
**`NEWSLETTER_HEALTHCHECK_URL`**이라는 Repository secret으로 저장합니다.
URL은 `https://hc-ping.com/<check-id>` 형태이며, 코드·채팅·커밋에 쓰지 않습니다.

`../notify_completion.py`는 LIVE 실행 성공 후 artifact 보존까지 끝나야 실행됩니다.
한국 날짜·완료 상태·미확인 전송 없음·모든 기사 전송 기록(또는 0건 안내 성공)을 확인한 후에만 ping합니다.
DRY_RUN·발송 실패·기록 이상은 성공 신호를 보내지 않습니다.
ping 장애는 경고만 남기고 뉴스를 재발송하지 않습니다. 따라서 이메일은 **미발행 또는 감시 신호 장애** 알림입니다.
완료 기록이 있는 후속 예약 실행은 같은 날짜의 성공 신호를 다시 보낼 수 있습니다.

## 2. Cloudflare 준비 (사용자 계정 작업)

Cloudflare **Workers Free** 계정을 사용합니다. 이 구성은 무료 플랜에서 지원하는
**SQLite Durable Objects**를 사용하며, 유료 플랜으로 전환하지 않습니다.
계정에 이미 유료 플랜이 있다면 무료 요금 보장은 할 수 없습니다.

GitHub fine-grained PAT를 새로 만들되:

- Repository access: **`basco-git/aiffel-work` 한 개만**.
- Repository permissions: **Actions: Read and write**, Metadata: Read(기본).
- Contents 쓰기·관리자 권한은 주지 않습니다. 짧은 만료 기간을 설정하고 갱신 일정을 남깁니다.
- 이 토큰은 해당 저장소의 Actions 실행 권한이므로 비밀값으로 취급합니다.

아래 명령은 이 폴더에서 실행합니다. Secret 명령의 입력 프롬프트에 붙여 넣고,
명령줄 인자·채팅·`.env`에 토큰을 쓰지 않습니다.

```powershell
npm ci
npm test
npm run check
npx wrangler login
npx wrangler deploy
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put WATCHDOG_HEALTHCHECK_URL
```

`WATCHDOG_HEALTHCHECK_URL`에는 **watchdog check**의 Ping URL을 입력합니다.
delivery check의 URL을 넣으면 안 됩니다. Worker에는 OpenAI 키·Discord 웹훅이 필요 없습니다.
`workers_dev=false`이고 HTTP 요청은 404만 반환합니다. 공개 복구 API는 없습니다.

새 환경에 처음 설치할 때는 `wrangler.jsonc`의 **`RECOVERY_ENABLED="false"`**로 관찰만 합니다.
현재 저장소 설정은 사용자 승인·연동 검증을 거쳐 **`"true"`**로 운영 중이므로 그대로 배포하면 복구가 켜집니다.
아직 토큰을 넣지 않은 최초 배포는 조회에 실패하며 복구하지 않습니다.
정상적인 cron·조회·watchdog 이메일을 확인한 다음에만 `"true"`로 바꾸고 `npm run deploy`합니다.
설정이 활성화되면 실제 Discord 발송과 OpenAI 이용 요금이 발생할 수 있습니다.
자동 POST는 하루 1회이며, 기존 GitHub 예약의 재시도와는 별도입니다.

### 뉴스 재발송 없는 실연동 시험

`npm run verify:live`는 배포된 Worker의 Secrets를 이용해 당일 GitHub 실행 이력을 읽고,
성공한 경우에만 watchdog check에 실제 신호를 보냅니다. Secret 값은 로컬로 가져오지 않습니다.

- 최대 30분 동안 유효한 임시 `*/2 * * * *` 예약을 추가합니다. Cloudflare 반영에 최대 15분 걸릴 수 있습니다.
- 임시 예약은 내부 `/verify` 경로만 호출하며, `recover()`·발송·복구 제한 기록 쓰기를 호출하지 않습니다.
- 로컬 도구가 성공 로그를 확인하면 원래 08:40 예약만 남기도록 재배포합니다. 실패해도 복원을 시도합니다.
- 현재 시험 도구는 당일 기존 LIVE 실행이 존재하는 경우를 검증하므로, 실제 발행을 먼저 확인한 날에 사용합니다.
- 로컬 도구를 강제 종료하면 정리 단계가 실행되지 않을 수 있습니다. 그때 `npm run deploy`로 원래 설정을 복원하세요.
  임시 경로는 30분 후 자체 만료되어 조회·신호 전송을 중단합니다.
- 시험 중에는 dashboard에서 별도 설정 변경·배포를 하지 마세요. 종료 시 로컬 기본 설정으로 복원됩니다.
- 이 시험은 실제 이메일 수신·08:40 정기 실행·자동 복구 POST의 실운영 검증을 대신하지 않습니다.

## 3. GitHub 반영 및 운영 검증

코드와 `.github/workflows/newsletter.yml` 변경이 **main에 반영되어야** 성공 신호 단계가 적용됩니다.
현재 작업 트리에서 테스트한 것만으로 운영에 적용되지 않습니다. 이번 변경에는 main 반영용 코드가 포함되어 있습니다.

| 시험 | 기대 결과 |
| --- | --- |
| 모의 테스트 | `npm test` 및 Python 테스트 통과, 실제 외부 발송 없음 |
| Cloudflare runtime 시험 | Miniflare/workerd·SQLite DO에서 정상 조회·ping 및 302/403 차단 확인 |
| GitHub DRY_RUN | 완료 ping 없음, 실제 전송 없음(LLM 요금은 발생할 수 있음) |
| 사용자 동의 후 LIVE 발행 | Discord 실제 수신, 완료 artifact, delivery check 성공 신호 |
| 같은 날 후속 실행 | 기사 재발송 없이 완료 기록 확인 |
| 예약 누락 모의 | 모의 API 0건에서 복구 POST 1회, 같은 날 재호출 0회 |
| 실행 존재·불명확 상태 모의 | 실패·취소·대기·진행 중이면 복구 POST 0회 |
| POST 응답 유실 모의 | 날짜 기록 유지, 자동 POST 재시도 없음 |
| 감시 이메일 시험 | 별도 시험 check로 누락 알림 수신 확인; 실제 완료 check에 가짜 성공 ping 금지 |

실제 예약 누락을 시험하려고 운영 workflow를 끄거나 발송 기록을 지우지 않습니다.
Cloudflare 로그의 `recovery_requested`는 요청 수락이지 발행 완료가 아닙니다.
`existing_live_attempt`이면 GitHub 실행과 Discord·artifact를 확인합니다.
Healthchecks에만 경고가 있으면 실제 발행과 ping 장애를 구별한 다음 조치합니다.

## 한계·중지

- Cloudflare가 GitHub를 대신해 뉴스를 생성하지는 않습니다. GitHub 전체 장애 시 복구도 실패하며 이메일만 남을 수 있습니다.
- GitHub와 Cloudflare가 모두 시작하지 않아도 Healthchecks의 마감 감시는 별도로 동작합니다.
  Healthchecks/이메일 자체 장애까지 완전 보장하지는 못합니다.
- 당일 실행 이력이 이미 있는 실패는 외부 자동 복구 대상이 아닙니다. Discord 수신·기록부터 확인하고
  안전할 때 새 **Run workflow**를 사용합니다. 미확인 전송·기록 유실에서 임의 재발송은 금지합니다.
- 감시 중지는 `RECOVERY_ENABLED="false"`로 배포하면 됩니다. 기존 GitHub 예약·중복 방지는 유지됩니다.
- Durable Object의 `lastAttempt`를 지우거나 binding 이름을 바꾸면 같은 날 복구 제한을 잃을 수 있습니다.
  임의 초기화하지 마세요. 기록에는 마지막 날짜와 요청 시각만 있고 기사·토큰은 없습니다.

공식 참고(2026-12-20 확인):
[Durable Objects 무료 SQLite](https://developers.cloudflare.com/durable-objects/platform/pricing/),
[Healthchecks cron·시간대](https://healthchecks.io/docs/cron/),
[Healthchecks 요금](https://healthchecks.io/pricing/).
감시 서비스의 무료 한도와 뉴스 생성 OpenAI 요금은 별개입니다.
