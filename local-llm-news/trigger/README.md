# 정시 실행 Worker (local-llm-news-trigger)

## 왜 필요한가

GitHub Actions 예약(`schedule`)은 이 저장소에서 늦게 시작하는 일이 반복됐습니다.

| 워크플로 | 예약(KST) | 실제 시작(KST) |
|---|---|---|
| Labor newsletter | 12-20 07:30·07:50·08:10 | 10:17·10:29·10:53 |
| Labor newsletter | 12-21 07:30·07:50·08:10 | 10:28·10:36·11:00 |
| Local LLM daily newsletter | 12-21 12:37(시험) | 12:51까지 시작 안 함 |

같은 날 Cloudflare Worker의 예약(08:40 KST)은 **08:40:53**에 워크플로를 실행했습니다(`workflow_dispatch`).
그래서 GitHub 예약은 05:00 KST로 일찍 걸어 두고(도착 시각이 일정하지 않음), 08:00 KST에는 Worker가 실행을 요청합니다. 먼저 발송한 쪽만 보내고 나중 것은 건너뜁니다.

## 동작

1. 매일 UTC 23:00(KST 08:00)에 Worker가 GitHub API로 `local-llm-news.yml`의 `workflow_dispatch`를 요청합니다(`dry_run=false`, `trigger=cloudflare`).
2. 실행 이름이 `발송 · cloudflare`로 붙습니다.
3. GitHub 예약 실행과 Worker 요청 실행은 첫 단계에서 오늘(KST) 성공한 `발송…`/`정기…` 실행을 찾고, 있으면 아무것도 하지 않고 끝납니다. 그래서 GitHub 예약이 05~08시 사이에 오면 그쪽이 보내고, 08:00 Worker 실행은 건너뜁니다.
4. Worker는 30분 넘게 늦은 예약이거나 요청에 실패하면 **다시 요청하지 않습니다**(중복 발송 방지). 그런 날은 GitHub 예약이 예비로 발송합니다.

## 배포 순서 (사용자 승인 뒤)

1. GitHub에서 fine-grained 토큰 생성: Repository access는 `basco-git/aiffel-work`만, Repository permissions는 **Actions: Read and write**(Metadata: Read 기본). 만료일을 짧게 두고 갱신 일정을 남깁니다.
2. 이 폴더에서:
   ```powershell
   npm install
   npm test                         # 시험 4개
   npx wrangler secret put GITHUB_TOKEN   # 1번 토큰을 붙여 넣음(화면·파일에 남기지 않음)
   npm run deploy
   ```
3. 확인: Cloudflare 대시보드의 Worker → Cron Triggers에 `0 23 * * *`이 보이는지, 다음 날 08:00 직후 Actions 목록에 `발송 · cloudflare`가 생기는지 봅니다.
