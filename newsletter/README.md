# 노사관계 뉴스레터

> **작업 재개:** [현재 상태·검증 결과·다음 작업 메모](NEXT_STEPS.md).
> 2026-12-20 실제 발행·완료 신호·Worker 조회·이메일 수신을 검증하고 사용자 승인으로 자동 복구를 켰습니다. 다음 정기 운영 결과는 확인 예정입니다.

## 완성 실행 파일과 자동 실행

`newsletter.py` 하나에 최신 수집·선정·초안·검수·Discord 발행 코드가 있습니다.
import만으로 네트워크를 호출하지 않으며, `python newsletter.py`로 실행하면
`run()` 결과의 `log`를 출력합니다. 비교 실습·직접 해보기 셀은 포함하지 않았습니다.
현재 작업 폴더에는 원본 노트북이 없어, 기존 최신 Python 코드에서 정리했습니다.
`newsletter_graph.py`는 기존 코드/테스트용 호환 진입점입니다.

```powershell
python -m pip install -r requirements.txt
python newsletter.py
```

설정은 환경 변수에서만 읽습니다. `OPENAI_API_KEY`, `NEWSLETTER_WEBHOOK_URL`은
코드에 적지 말고, 로컬 실행 환경 또는 GitHub Secrets에서 설정하세요.
`OPENAI_MODEL`은 선택 사항이며 기본 `gpt-4.1-mini`입니다.
`DRY_RUN`은 미설정 시 안전 모드입니다. DRY_RUN도 LLM 작성·검수 요금은 발생합니다.

### GitHub Actions

저장소 루트의 [newsletter.yml](../.github/workflows/newsletter.yml)이
매일 **한국 시간 오전 7시 30분(UTC 전날 22:30)**에 실행합니다.
누락·실패 보완을 위해 **오전 7시 50분·8시 10분**에도 같은 작업을 확인 실행합니다.
Actions 스케줄은 지연될 수 있으며, 기본 브랜치에 워크플로가 있어야 정기 실행됩니다.
GitHub Settings → Secrets and variables → Actions에 다음 Repository secrets를 추가하세요.

- `OPENAI_API_KEY`: OpenAI API 키
- `NEWSLETTER_WEBHOOK_URL`: Discord 웹훅 주소

Actions → **Labor newsletter** → **Run workflow**에서 직접 실행할 수 있습니다.
`dry_run`은 기본 체크(실제 발송 없음)이며 체크 해제 시 Discord로 발송합니다.
정기 실행은 `DRY_RUN=0`으로 실제 발송합니다. 작업 제한 시간은 20분이고,
중복 실행은 동시에 발송하지 않도록 대기시킵니다.
자동화를 켜려면 코드와 workflow를 GitHub 기본 브랜치에 올려야 합니다.

#### 발행 누락·중복 방지

- 정기 예약은 KST **07:30 / 07:50 / 08:10**이며, 첫 발행이 완료되면 나머지는
  당일 완료 기록을 보고 수집·LLM·Discord 호출 없이 종료합니다. 수동 실제 발행도 같은 기록을 확인합니다.
- `NEWSLETTER_STATE_FILE`은 Actions에서 `newsletter/.state/delivery.json`을 가리킵니다.
  발행할 검수 통과 초안, 전송 성공한 기사 주소, 완료 여부를 즉시 파일에 기록하고,
  성공·실패에 관계없이 해당 파일을 **Actions artifact로 14일 보존**합니다.
  다음 실행은 같은 한국 날짜의 최신 기록을 복원합니다. 키·웹훅 주소·검수 원문은 기록에 넣지 않습니다.
- 일부 메시지만 전송하고 확정된 HTTP 오류가 나면, 다음 보완 실행은 저장해 둔
  발행 계획에서 미전송 기사만 보냅니다. 기사 재선정·재작성을 반복하지 않습니다.
- Discord 오류는 `publish_failed=True`와 종료 코드 1로 표시하여 Actions가 실패로 끝납니다.
  설치·수집·작성 단계에서 실패한 경우도 완료로 표시하지 않아 다음 예약에서 재시도할 수 있습니다.
- 검수 통과 기사가 0건이면 **“오늘은 검수 통과한 기사가 없습니다”** 안내를 한 번 보내고
  당일 발행 완료로 기록합니다. 모든 수집 소스가 실패한 경우는 기사 없음과 구별해 실패로 처리합니다.
- 타임아웃·연결 단절처럼 **전송했는지 불명확한 경우에는 중복 방지를 위해 자동 재전송하지 않습니다.**
  전송 직전의 미확인 기록을 보존하고 실패로 표시하므로 Discord 수신 여부를 사람이 확인해야 합니다.
- 이전 실제 실행이 있는데 발송 기록 artifact가 없거나, 기록이 손상·다른 워크플로에서 생성된 경우도
  중복 방지를 위해 중단합니다. 기록을 임의 삭제하면 재발송될 수 있으므로 먼저 Discord를 확인해야 합니다.
  artifact는 있지만 이후의 실제 시도보다 오래된 경우도 업로드 유실 가능성 때문에 중단합니다.
  수동 재시도는 기존 실행의 **Re-run jobs가 아니라 Run workflow로 새 실행**을 만들어 주세요.
- DRY_RUN은 실제 완료 기록을 바꾸지 않습니다. 로컬에서도 실행 간 중복 방지가 필요하면
  `NEWSLETTER_STATE_FILE`을 쓰기 가능한 파일 경로로 설정하세요. 미설정 로컬 실행에는 실행 간 기록이 없습니다.
- GitHub가 **세 예약을 모두 누락하면 이 장치도 시작되지 않습니다.** 독립적인 누락 감지·복구까지
  필요하면 외부 스케줄러/감시가 별도로 필요합니다. 네트워크 응답 유실·프로세스 중단·기록 업로드 실패까지 포함한
  엄밀한 1회 전송은 Discord webhook만으로 보장할 수 없습니다.

#### 독립 외부 감시·자동 복구 (활성화)

[Cloudflare Worker + Healthchecks 설정 안내](watchdog/README.md)를 추가했습니다.
08:40 KST에 당일 실제 실행이 전혀 없을 때만 하루 1회 복구 요청하고,
09:10까지 발행 완료 신호가 없으면 Healthchecks에서 이메일로 알리는 구성입니다.
감시 Worker 자체는 별도 check로 08:50 마감 감시합니다.
`notify_completion.py`는 LIVE 발송과 기록 보존이 성공한 경우에만 완료 신호를 보냅니다.
**실제 GitHub 조회·완료 신호·이메일 수신을 확인하고 사용자 승인으로 자동 복구를 켰습니다.**
`RECOVERY_ENABLED=true`이며, 당일 실제 실행이 전혀 없을 때만 하루 최대 1회 요청합니다. 실제 누락 복구는 모의 테스트로만 확인했고,
다음 날 정상 예약의 시작·중복 생략·감시 결과도 계속 확인해야 합니다.

추가 일회성 예약: [newsletter-once.yml](../.github/workflows/newsletter-once.yml)은
**2026-12-19 한국 시간 오후 8시(UTC 11:00)**에 실제 발송하도록 설정했습니다.
기존 매일 오전 7시 30분 예약과는 별개입니다. cron은 연도를 지정할 수 없어
실행 시 한국 날짜가 `2026-12-19`인지 확인하며, 다른 날짜·다음 해에는 발송을 건너뜁니다.
실제 발송 시각은 Actions 대기와 수집·작성·검수 시간만큼 늦어질 수 있습니다.
현재 이 일회성 워크플로는 예약 미실행 후 수동 발행으로 대체하여 비활성화한 상태입니다.

## Colab에서 코드만 복사해 실행

`newsletter.py`는 필요한 RSS/API 수집 함수를 모두 포함하므로,
다른 프로젝트 파일을 업로드하지 않아도 됩니다. Python 3.10 이상이 필요합니다.

첫 셀에서 외부 패키지를 설치합니다.

```python
%pip install "langgraph>=1.0,<2.0" "feedparser>=6.0,<7.0" "requests>=2.32,<3.0" "beautifulsoup4>=4.12,<5.0" "tzdata>=2024.1"
```

다음 셀에 **`newsletter.py` 전체 코드**를 붙여 넣고 실행하세요.
실제 수집에는 인터넷 연결이 필요합니다. 개별 파일 `daily_papers.py`,
`labor_api.py`, `rss_check.py`도 독립 실행·테스트용으로 그대로 유지합니다.

## 키 없는 노동 분야 공식 API: Federal Register

미국 정부 OFR/GPO가 제공하는 Federal Register API에서 **노동부(DOL)와
전국노동관계위원회(NLRB)** 발행 규정·제안 규칙·공고를 조회합니다.
한국 노동법 자료가 아니라 **미국 노사관계·노동 규제 참고 자료**이며,
부처 전체를 조회하므로 통계 조사 등 노동법 외 행정 공고도 포함될 수 있습니다.

```python
from labor_api import from_federal_register

articles = from_federal_register(hours=72)
```

`source`, `title`, `url`, `published_at`, `summary` 다섯 필드로 반환합니다.
`summary`는 API의 `abstract`이며, 없으면 빈 문자열입니다.
**API는 날짜만 제공하므로 `published_at`은 `YYYY-MM-DD`입니다.**
정확한 발행 시각을 만들지 않고, 72시간과 겹치는 미국 동부 날짜(서머타임 반영)를
모두 조회합니다. 따라서 경계일에는 실제 72시간보다 오래된 글이 포함될 수 있습니다.

`newsletter.py`의 `API_SOURCES`에 `from_hf_papers`와
`from_federal_register`를 등록했습니다. `collect`가 순회하고, 한 API가 실패해도
다른 API와 RSS는 계속 처리합니다. 기존 제목 필터·주소 중복 제거를 함께 적용합니다.
그래프 연결 순서는 유지하며, 수집 결과는 State를 통해 `select`로 전달합니다.

### 공식 문서와 사용 한도 (2026-12-19 확인)

- [공식 API 설명 및 사용 조건](https://www.federalregister.gov/reader-aids/developer-resources/rest-api):
  **키 불필요**, 검색 결과 중 **처음 2,000건만 페이지 접근 가능**.
- [공식 대화형 문서](https://www.federalregister.gov/developers/documentation/api/v1)
  / [OpenAPI JSON](https://www.federalregister.gov/developers/documentation/api/v1.json):
  `GET /api/v1/documents.json`, `per_page` **최대 1,000건**.
- 위 공식 문서에는 초당·시간당 요청 횟수의 **숫자 제한이 명시되어 있지 않습니다**.
  무제한을 보장한다는 뜻은 아닙니다. HTTP 429 등 오류는 호출자에게 전달하며,
  `collect`는 실패한 API 이름을 로그에 남깁니다.
- 이 구현은 날짜별로 조회해 검색 접근 한도를 피하고, 하루에도 2,000건을 넘으면
  일부만 반환하지 않고 오류로 알립니다. 정상적인 72시간 조회는 보통 4개 날짜를 요청합니다.
- 서비스는 정부 제공이지만 웹 XML판 자체는 법적 정본이 아닙니다.
  법률 검토·인용에는 govinfo의 공식 판본을 대조하세요. NARA/OFR 로고·인장 재사용도 금지됩니다.

## Hugging Face Daily Papers

공식 [Hub API 안내](https://huggingface.co/docs/hub/api)가 연결하는
[OpenAPI 명세](https://huggingface.co/.well-known/openapi.json)의
`GET /api/daily_papers`를 확인했습니다(2026-12-19).
`date=YYYY-MM-DD`, 0부터 시작하는 페이지 `p`, `limit`(최대 100)을 지원합니다.
공개 조회는 별도 토큰 없이 요청합니다.

```python
from daily_papers import fetch_daily_papers

papers = fetch_daily_papers(hours=48)
for paper in papers:
    print(paper)
```

- 기간 내 UTC 날짜를 모두 조회하고 페이지를 순회합니다.
- `paper.submittedOnDailyAt`을 소개 시점으로 사용합니다. 논문 자체의
  `paper.publishedAt`이나 최상위 `publishedAt`으로 대체하지 않습니다.
- API가 소개 날짜를 자정으로 제공할 수 있어 실제 시·분까지의 정확도는 보장되지 않습니다.
  제공된 시각 기준으로 최근 `hours`시간(양쪽 경계 포함)을 판정합니다.
- `paper.upvotes >= 10`만 남기고 논문 ID 중복을 제거합니다.
- 결과는 `source`, `title`, `url`, `published_at`, `summary` 다섯 필드입니다.
  `published_at`에는 소개 시각을, `summary`에는 `paper.summary` 초록 원문을 넣습니다.
  `ai_summary`는 사용하지 않습니다. RSS의 추가 통계 필드인 `summary_chars`는 넣지 않습니다.
- 소개 시각·제목·초록·ID가 없거나 잘못된 항목은 제외합니다.
  접속·HTTP·JSON 오류는 예외로 전달하므로 빈 결과와 구분할 수 있습니다.
- 기본 조회 기간은 72시간입니다. `collect`에서도 같은 기간으로 호출합니다.
  API 요청 실패는 `collect`에서 이름을 로그에 남기고 RSS 결과를 유지합니다.

## 노동 분야 RSS 점검

`rss_check.py`는 그래프와 독립적으로 실행합니다. 기존 노드와 연결은 바꾸지 않습니다.

| 매체 | 관심 분야와의 관련성 | RSS 주소 확인 출처 |
| --- | --- | --- |
| 매일노동뉴스 | 노사관계·노동정책·판결 기사 및 평석 | [공식 RSS 안내](https://www.labortoday.co.kr/rssIndex.html) |
| 참여와혁신 | 산업·노동·노동조합·정책 보도 | [공식 RSS 안내](https://www.laborplus.co.kr/rssIndex.html) |
| 노동과세계 | 민주노총 발행, 노동조합 현장·노동법률 보도(노동계 관점) | [공식 RSS 안내](https://worknworld.kctu.org/rssIndex.html) |

세 매체 모두 공식 안내의 전체기사 RSS(`/rss/allArticle.xml`)를 사용합니다.
노동 전문 매체의 전체 피드를 점검하며, 개별 기사의 노사관계·노동법 관련성 필터는 아직 적용하지 않습니다.

```sh
python -m pip install -r requirements.txt
python rss_check.py
```

Colab에서 파일을 업로드했다면:

```python
%pip install feedparser requests beautifulsoup4
from rss_check import main
results = main()
```

- 실행 시각 기준 직전 7일(168시간), 경계 포함. 미래 시각은 제외합니다.
- 원문의 발행 시각을 사용하며, 시간대가 없는 국내 매체 발행일은 KST로 해석합니다.
- 기사마다 제목·발행일·링크·요약 글자 수(공백 포함/제외)를 출력합니다.
- 요약은 RSS의 `summary`/`description`입니다. AI 생성 요약이나 본문 전체가 아닙니다.
  HTML·스크립트를 제거하고 엔티티를 해석한 뒤 연속 공백을 하나로 정리한 텍스트의
  Python `len()` 값을 셉니다. 요약 미제공은 0자로 표시합니다.
- 날짜 불명·요청 실패는 별도 표시합니다. 피드에 수록된 기사만 확인하므로,
  출력 건수는 해당 매체의 일주일 전체 기사 수를 보장하지 않습니다.
- 원문 본문은 수집하지 않으며, 외부 재배포 전에는 각 매체의 이용 조건을 확인하세요.

## 그래프

### publish 노드: 기본 발송 금지

`publish`는 **`verified`만** 순회하고, 각 기사에서 `headline`, `summary`, `why`,
`source`, `url`, `published_at` 여섯 필드만 뽑아 Discord 카드로 변환한 뒤 `send()`에 전달합니다.
검수 원문·선정 순서·내부 상태는 전송하지 않습니다.
`DRY_RUN`이 정확히 문자열 `"0"`일 때만 전송하며, 없거나 다른 값이면
`send()`를 호출하지 않고 실제 발송 0건을 기록합니다. `send()` 자체에도 같은 안전장치가 있습니다.

현재 발송 채널은 **Discord webhook**입니다. 발신 이름은 `DISCORD_SENDER_NAME = "로동뉴우스"`이며,
전송 JSON의 `username`으로 지정해 Discord 웹훅 기본 이름보다 우선 적용합니다.
소스별 카드 색은 `SOURCE_COLORS`에서
설정하며, 알 수 없는 소스는 회색입니다. 머리말에는 한국 날짜와 발행할 기사 헤드라인 목록을 넣습니다.
검수 탈락 기사는 목록에도 노출하지 않습니다.
Discord 한도에 맞춰 content 2,000자, 제목 256자, 설명 4,096자,
field 값 1,024자, 메시지당 카드 10개·카드 텍스트 합계 6,000자를 지킵니다.
긴 필드는 말줄임하고, 합계가 넘으면 여러 메시지로 나눕니다.
이모지는 보수적으로 UTF-16 길이로 계산하며 멘션은 비활성화합니다.
한도 출처: [Discord 공식 문서](https://docs.discord.com/developers/resources/message#embed-limits).

#### 짧은 텍스트 카드

- 머리말: `📰 데일리 워크 & 세이프티 (Daily Work & Safety)`, `📅 한국 날짜`, `📌 오늘의 헤드라인`.
- 카드: 소스 색상의 이모지 제목, `📝 핵심 요약`, `💡 왜 중요한가요?`,
  `🔗 원문 보기`, `🏷️ 출처 · 발행일`만 표시하며 사진은 넣지 않습니다.
- 이미지 수집·원문 페이지의 `og:image` 조회 기능도 제거했습니다.
- LLM에 핵심 요약은 1~2문장·140자 이내, 중요성은 1문장·80자 이내로 요청하고,
  두 칸의 중복 설명을 피하도록 지시합니다. 실제 출력도 해당 길이로 제한합니다.
  길이를 넘으면 말줄임한 **실제 발행 문장**을 근거성 검수에 사용합니다.
  공백 포함·이모지 UTF-16 길이 기준이며, 근거 요약 원문은 줄이지 않습니다.

예시 형식(실제 기사 내용 아님):

```text
📰 데일리 워크 & 세이프티 (Daily Work & Safety)
📅 YYYY-MM-DD · 오늘의 기사 2건
📌 오늘의 헤드라인
1. 첫 번째 헤드라인
2. 두 번째 헤드라인

🔵 첫 번째 헤드라인
📝 핵심 요약
한국어로 정리한 기사 요약
💡 왜 중요한가요?
노사관계에서의 의미
🔗 원문 보기
🏷️ 매일노동뉴스 · YYYY-MM-DD
```
실제 발송을 원할 때만 다음 환경 변수를 설정하세요.

```powershell
$env:DRY_RUN = "0"
$env:NEWSLETTER_WEBHOOK_URL = "Discord에서 복사한 HTTPS 웹훅 주소"
```

Colab에서는 `os.environ["DRY_RUN"] = "0"`과
`NEWSLETTER_WEBHOOK_URL`도 실행 환경에서 설정합니다. 주소를 노트북·코드에 저장하지 마세요.
미설정·잘못된 URL이면 전송하지 못합니다. 실험할 때는 `DRY_RUN="1"`로 두세요.
발송 전 데이터와 목적지를 확인해야 합니다.

HTTP 2xx 응답을 받은 건수만 `published_count`와 `log`에 기록하며,
필수 값 누락은 제외하며, 발송 도중 실패하면 남은 메시지는 보내지 않습니다.
HTTP 리다이렉트는 따라가지 않습니다.
이 건수는 수신 서버의 성공 응답 기준이며 최종 독자에게 전달되었음을 보장하지 않습니다.
확정된 실패는 보완 예약에서 미전송분을 재시도하며, 전송 후 응답이 유실된 경우에는
중복 방지를 위해 보류합니다. 세부 사항은 위의 발행 누락·중복 방지 절을 참고하세요.

### verify 노드: 원문 요약 대비 근거성 검수

모든 report worker가 끝나면 `verify`가 각 초안의 원문 요약(`source_summary`)과
`headline`, `summary`, `why`를 LLM에 함께 보내 판정합니다.
현재 세 번째 생성 필드인 `why_it_matters`를 검수 요청에서는 `why`로 전달하며,
교체한 draft 함수가 `why` 필드를 반환해도 지원합니다.

- `headline`, `summary`는 받은 요약에 근거해야 하며 주체·조건·확실성을 왜곡하면 안 됩니다.
- `why`는 의미·영향에 대한 해석을 허용하지만, 원문에 없는 숫자·이름·날짜 등
  새로운 구체적 사실을 추가하면 탈락하도록 요청합니다.
- 번역·음역·의역과 동등한 수량의 단위 변환은 오류로 보지 않습니다.
- 통과한 보고서만 새 State 필드 `verified`에 선정 순서대로 저장합니다.
  1차 탈락 시 사유를 `draft(..., verification_feedback=...)`에 전달해
  원래 받은 요약을 근거로 **한 번만** 다시 쓰게 하고 다시 검수합니다.
  재검수 통과 시 수정된 초안을 `verified`에 저장하며, 또 탈락하면 버립니다.
  기사별 문제점·재작성·재검수 탈락 사유와 **재작성 후 통과 건수**를 `log`에 기록합니다.
  첫 검수 통과 기사는 다시 쓰지 않습니다. 검수 재작성은 별도 한글 재작성 호출을
  연쇄 실행하지 않으며, 재작성과 재검수에도 API 요금이 발생합니다.
- 검수할 초안이 없으면 LLM을 호출하지 않고 `verified=[]`를 반환합니다.
  필수 입력 누락은 호출 전에 탈락 처리하며, 잘못된 LLM 판정이나 API 오류를
  자동 통과로 바꾸지 않습니다.
- 검수는 OpenAI API를 사용해 별도 요금이 발생합니다. LLM의 근거성 판정이며,
  실제 원문 전체에 대한 대조나 외부 사실 확인, 판정의 정확성을 보장하지 않습니다.

```python
result = graph.invoke({"log": []})
for item in result.get("verified", []):
    print(item["draft"])
```

### report 노드: 기사별 병렬 초안 작성

`select` 다음의 조건부 라우터가 선택 기사마다 `Send("report", ...)`를 만들어
동시에 실행합니다. 각 worker는 한 기사만 받아 `draft(title, summary)`를 호출하고
`headline`(제목), `summary`(핵심 요약), `why_it_matters`(노사관계에서의 의미)를 작성합니다.
작성에는 기존 `OPENAI_API_KEY`와 `OPENAI_MODEL` 설정을 사용합니다.

- `MIN_SUMMARY = 100`: 제공 요약의 앞뒤 공백을 제외한 Python `len()`이
  이 값보다 짧으면 LLM을 호출하지 않고 제외 사유·길이를 `log`에 기록합니다.
  정확히 100자면 작성하며, 빈 요약·누락·문자열이 아닌 요약은 0자로 취급합니다.
- 검수용 요약 원문은 공백도 바꾸지 않고 `reports[*].source_summary`에 보존합니다.
  생성된 세 칸은 `reports[*].draft`에 별도로 저장합니다.
- 생성된 `headline` 또는 `summary`에서 알파벳 등 문자 중 한글 비율이
  `MIN_KOREAN_RATIO = 0.2`(20%) 미만이면 한국어 재작성을 **한 번만** 요청합니다.
  공백·숫자·기호는 비율에서 제외하며, 문자가 없으면 한글 부족으로 간주합니다.
  재요청 기사와 부족한 필드를 `log`에 기록합니다. 재작성도 API 요금이 발생합니다.
  두 번째 결과도 한글이 부족하면 더 호출하지 않고 경고 로그와
  `reports[*].korean_warning = True`를 남겨 이후 검수에 전달합니다.
- `reports`와 `log`에는 리스트 병합 reducer가 있어 병렬 쓰기 충돌을 피합니다.
  `selection_index`로 선정 순서를 보존하며, 표시할 때는 이 값으로 정렬할 수 있습니다.
- 모든 report worker가 끝난 후 `verify`를 한 번 실행합니다.
  모두 짧아서 제외된 경우에도 제외 로그와 빈 보고서 목록을 가지고 검수 단계로 갑니다.
- **선택 기사가 0건이면 report와 verify를 건너뛰고 publish로 바로 갑니다.**
- 초안 API/검증 오류는 그대로 알립니다.

```python
result = graph.invoke({"log": []})
for item in sorted(result.get("reports", []), key=lambda item: item["selection_index"]):
    print(item["draft"])
    # item["source_summary"]는 추후 검수용 원문
```

### select 노드: 비교 토너먼트

`select`는 `articles`를 40건씩 나누어 각 조에서 최대 8건을 남기고,
통과 기사 전체를 한 번에 비교해 최종 최대 5건을 `selected_articles`에 저장합니다.
기사별 점수는 계산하지 않습니다. 노사관계 관련성·영향·정책/판결 변화·시의성을
상대 비교하고 중복 보도를 줄이도록 요청합니다. 각 조와 본선의 전후 건수는 `log`에 남습니다.
8건 이하 조는 전원 통과하고, 본선 후보가 5건 이하면 전원 선정하므로
불필요한 LLM 호출을 하지 않습니다. 수집 기사가 없으면 LLM을 호출하지 않고 종료합니다.

OpenAI API는 **키와 사용 요금이 필요**합니다(무료 수집 API와 별개).
비교 시 기사 출처·제목·주소·발행일·요약을 OpenAI에 전송합니다.
기본 모델은 `gpt-4.1-mini`이며 `OPENAI_MODEL` 환경 변수로 변경할 수 있습니다.
변경 모델은 Chat Completions의 JSON Schema 출력을 지원해야 합니다.
Colab에서는 전체 코드 실행 전에 다음 셀로 키를 설정할 수 있습니다.

```python
import os
from getpass import getpass
os.environ["OPENAI_API_KEY"] = getpass("OpenAI API key: ")
```

응답 스키마에 정확한 선정 개수와 허용 ID를 명시하고,
잘못된 선정 ID(개수/중복/범위)·파싱 오류는 최대 2회 재요청합니다.
재요청도 API 사용 요금이 발생할 수 있습니다.
3회 검증 실패·키 누락·API 오류는 오류로 알립니다.
실패를 빈 결과나 임의의 기사 선정으로 숨기지 않습니다.
모델에 최종 후보 전체를 한 번에 보내므로 매우 많은 기사나 긴 요약은
모델의 문맥 한도에 걸릴 수 있습니다.

### collect 노드

`collect(state, hours=72)`는 `SOURCES`의 RSS와 `API_SOURCES`의 API들에서 호출 시각 기준 최근
`hours`시간(양쪽 경계 포함)의 기사를 모읍니다. 날짜 불명·미래 기사와 빈 주소는 제외합니다.
RSS와 API 결과를 합친 뒤 주소의 `utm_`으로 시작하는 쿼리 파라미터만 제거해 중복을 비교하고,
먼저 발견한 기사의 원래 주소를 유지합니다(RSS 우선). 다른 파라미터·순서·fragment는 바꾸지 않습니다.
응답 지연·접속 실패·HTTP 오류·피드가 아닌 응답은 소스 이름을 로그에 남기고 건너뜁니다.
기간 내 유효한 주소가 있는 기사 중 제목에 `할인`, `이벤트`, `웨비나`가 포함되면
제외하고 합계를 로그에 남깁니다. HTML을 제거한 제목을 기준으로 하며,
여러 키워드가 들어 있어도 한 번만 셉니다. 제외 건수는 주소 중복 제거 전 RSS 항목 기준입니다.

```python
import newsletter_graph as workflow

result = workflow.collect({"log": []}, hours=48)
articles = result["articles"]
print(result["log"])
```

State는 `log`, `articles`, `selected_articles`, `reports`, `verified`, `published_count`,
`publish_failed`, `collection_failed`를 저장하므로
`graph.invoke()`에서도 수집 기사가 `select`로 전달됩니다.
결과의 `selected_articles`에서 최종 기사를 확인할 수 있습니다.
직접 노드를 호출한 로그에는 타임스탬프가 없고,
그래프에서 실행하면 공통 래퍼가 실행 시각을 붙입니다.
그래프는 기본 72시간을 사용하며, 재컴파일 없이 기간을 바꾸려면:

```python
from functools import partial
workflow.collect = partial(workflow.collect, hours=48)
result = workflow.graph.invoke({"log": []})
```

`collect`는 실제 RSS와 API를 수집하고 `select`는 LLM 비교 선정을 하며,
`report`는 기사별 병렬 초안을 작성하고 `verify`는 원문 요약 대비 근거성을 검수합니다.
`publish`는 기본 발송 금지이며, 명시적으로 활성화할 때만 설정된 webhook으로 발송합니다.

각 로그 앞에는 해당 노드의 실행 시작 시각이 붙습니다.
형식은 `[2026-12-19T12:00:00.123+09:00] collect: ...`이며,
실행 환경의 로컬 시간대와 UTC 오프셋을 사용합니다(Colab에서는 보통 UTC).
공통 실행 래퍼가 시각을 붙이므로 노드 함수를 교체해도 동일하게 적용됩니다.
이미 상태에 있던 로그는 변경하지 않습니다.

```mermaid
flowchart LR
    START([시작]) --> collect --> select
    select -->|기사마다 Send 병렬 실행| report
    select -->|선정 0건| publish
    report --> verify --> publish --> END([종료])
```

## 실행

Python 3.10 이상에서 실행합니다.

```sh
python -m pip install -r requirements.txt
python newsletter.py
python newsletter.py --diagram
python -m unittest -v
```

`--diagram`은 실제 컴파일된 그래프의 Mermaid 소스를 출력합니다.

Colab/Jupyter에서 코드를 셀에 붙여 넣어 실행해도 커널의 `-f` 인자는
자동으로 무시합니다. 노트북에서 실행과 그림 표시를 직접 제어하려면:

```python
from IPython.display import Markdown, display

result = graph.invoke({"log": []})
print("\n".join(result["log"]))
display(Markdown("```mermaid\n" + graph.get_graph().draw_mermaid() + "\n```"))
```

Mermaid 렌더링을 지원하지 않는 노트북에서는 소스만 보일 수 있습니다.
이미지로 표시하려면 `display(Image(graph.get_graph().draw_mermaid_png()))`를
사용할 수 있습니다(`from IPython.display import Image` 필요, 기본 설정은
외부 Mermaid 렌더링 서비스에 연결하므로 인터넷이 필요합니다).

## 노드 함수 교체

노드는 실행 시점에 `newsletter` 모듈에서 이름으로 함수를 찾습니다.
따라서 `newsletter.py` 안에서 같은 이름의 함수를 재정의하면 그 노드만
바뀌며, 이미 컴파일된 `graph`를 다시 만들 필요가 없습니다.
함수는 상태 전체가 아니라 바꿀 필드만 반환합니다.
예를 들어 `{"log": ["한 줄"]}`은 로그를 추가하고,
`select`는 `selected_articles`도 함께 반환합니다.

노트북이나 다른 파일에서 재정의할 경우에는 **모듈에도 반영**해야 합니다.
외부 파일에서 단순히 `def select(...)`만 쓰면 그 파일의 함수만 바뀝니다.

```python
import newsletter_graph as workflow

def select(state: workflow.NewsletterState) -> dict:
    return {"log": ["select: 새 선정 기준을 적용할 예정입니다."]}

workflow.select = select
result = workflow.graph.invoke({"log": []})
print("\n".join(result["log"]))
```

함수 교체는 다음 실행 전에 수행하세요. 실행 중 교체나 비동기 함수 교체는
이 골격의 지원 범위가 아닙니다.

## 노사관계 뉴스레터 진행 과정

목표: 노사관계 뉴스를 모아 중요도를 비교하고, 원문 요약에 근거한 한국어 초안만 Discord로 발행하는 일일 에이전트를 만듦.

| 순서 | 한 일 | 결과 |
|---|---|---|
| 1 | 수집·선정·작성·검수·발행의 LangGraph 흐름과 실행 로그를 구성함 | `collect → select → report → verify → publish`, 로그에 실행 시각 표시 |
| 2 | 노동 분야 RSS와 키 없는 공식 API를 연결함 | 국내 노동 매체 RSS 3개, HF Daily Papers, 미국 노동부·NLRB Federal Register를 공통 필드로 수집 |
| 3 | `daily_papers` 모듈을 찾지 못하는 실행 오류를 해결함 | 외부 프로젝트 파일에 의존하지 않도록 수집 함수를 한 파일에 통합함 |
| 4 | 기사별 점수 대신 후보 간 비교로 선정함 | 40건씩 예선에서 최대 8건, 통합 본선에서 최대 5건 선정; 0건이면 LLM 호출 생략 |
| 5 | 선정 ID 검증 오류를 보완함 | 정확한 개수·허용 ID를 스키마에 넣고 중복을 검사하며 잘못된 응답은 최대 2회 재요청함 |
| 6 | 기사별 초안 작성을 `Send`로 병렬화함 | 제공 요약 100자 미만은 제외, 원문 요약을 별도 보존, 한글 부족 시 한 번만 재작성함 |
| 7 | 원문 요약 대비 근거성을 LLM으로 검수함 | 해석·번역·동등한 단위 변환은 허용; 새 사실 추가를 검사하고 탈락 사유를 전달해 한 번 재작성·재검수함 |
| 8 | 검수 통과 기사만 Discord로 발행하도록 구성함 | 소스별 카드 색, 오늘의 헤드라인 머리말, 글자 수 한도·메시지 분할, `DRY_RUN=0`일 때만 전송 |
| 9 | 완성 실행 코드와 자동화 설정을 정리함 | `newsletter.py`, `requirements.txt`, 매일 KST 07:30·수동 실행·20분 제한의 GitHub Actions 작성 |
| 10 | 별도 제출 작업 폴더에서 기능을 재검증함 | 모의 LLM·전송 기반 테스트 77개 통과; 병렬 실행, 재작성 횟수, 비밀값 미출력, Discord 길이 제한을 검사함 |

### 확인 범위와 남은 확인

- Federal Register는 실제 호출로 10건 수집을 확인했음. 국내 법령 자료가 아닌 미국 참고 자료임.
- 자동 테스트는 모의 LLM 응답·모의 웹훅 전송 기준임. 이후 수동 실행에서 실제 OpenAI 처리·5건 전송 성공과 사용자의 Discord 수신 확인까지 진행했음. 자동 검수의 정확성을 보장하는 것은 아님.
- GitHub Secrets 등록은 확인했으나, 예약 실행 성공은 아직 확인하지 못했음. 수동 실행 성공과 예약 트리거 정상 동작은 구분해서 확인해야 함.
- Actions 예약은 지연될 수 있으며 정확한 시각 실행을 보장하지 않음. 이 작업 자체에 웹 앱 실행 URL은 없음.

## 회고 (노사관계 뉴스레터)

- 여러 파일로 나눈 코드를 노트북에서 실행할 때 `ModuleNotFoundError`가 발생했음 → 배포용 `newsletter.py`를 독립 실행 가능하게 만들고 기존 파일명은 호환 진입점으로 남김.
- PowerShell에서 Python의 `import os`를 실행해 인식되지 않았음 → Python·Colab 설정과 PowerShell의 `$env:` 설정을 구분해 안내함.
- LLM이 선정 ID의 개수·중복·범위 검사를 통과하지 못한 오류가 발생했음 → 프롬프트만 믿지 않고 구조화된 출력과 코드 검증, 제한된 재요청을 함께 사용함.
- 원문 요약과 생성 요약을 같은 값으로 취급하지 않도록 분리했음 → `source_summary`는 검수 근거로 보존하고, 발송에는 검수 통과 초안만 사용함.
- 재작성이 끝없이 반복되지 않도록 한글 재작성과 검수 재작성의 호출 횟수를 각각 제한했음 → 검수 재작성 뒤에도 탈락하면 발행 대상에서 제외함.
- 일반 JSON webhook과 Discord 메시지는 형식이 달랐음 → Discord의 `content`·`embeds` 형식과 개별·합계 글자 수 제한을 반영함.
- 테스트 통과와 실제 서비스 실행은 구분해야 함 → 실제 수동 발송·수신까지 확인했으며, 다음 날 예약 실행과 누락 감지·복구는 추가 확인·보완할 항목으로 남김.

### 카드형 발행 후속 개선

- 이모지 머리말·소스별 이모지·대표 이미지·원문 링크가 있는 카드로 확장함.
- 이미지 조회 실패가 뉴스 발송 실패로 이어지지 않도록 텍스트 카드로 대체함.
- 이미지 추출·허용 도메인·조회 제한·DRY_RUN 무접속·긴 URL을 포함한 카드 합계 제한을 추가 검사하여 전체 테스트 **87개 통과**함.
- 실제 Discord 렌더링은 모의 전송 테스트만으로 확인할 수 없으므로, 실제 수신 후 이미지 표시 여부를 확인해야 함.

### 실제 수신 확인 후 간소화

- 2026-12-19 오후 8시 일회성 예약은 실행 기록이 생성되지 않았음. 정확한 미실행 원인은 확인하지 못했으며, 키·웹훅 오류로 단정하지 않음.
- 늦은 중복 발송을 막기 위해 일회성 워크플로를 비활성화한 뒤 수동 실행했고,
  [20:39 실행 결과](https://github.com/basco-git/aiffel-work/actions/runs/50482696893)에서 123건 수집·5건 검수 통과·5건 전송 성공을 확인함. 사용자가 Discord 수신도 확인함.
- 사용자가 사진 비율에 따라 카드가 보기 좋지 않다고 피드백함 → 사진과 이미지 조회를 제거하고 텍스트 카드로 단순화함.
- 머리말을 `데일리 워크 & 세이프티 (Daily Work & Safety)`로 바꾸고, 발신 이름 `로동뉴우스`는 유지함.
- 핵심 요약은 140자, 중요성은 80자로 줄이고 원문 요약과 근거성 검수는 유지함. 당시 예약 미실행 자동 복구는 미구현이었으며, 이후 아래 보완을 진행함.
- 사진 미포함·원문 페이지 무접속·새 제목·짧은 문장의 검수 전달 검사를 포함해 전체 테스트 81개 통과함. 기존 이미지 기능 테스트는 기능 제거에 맞춰 교체함.

### 예약 발행 신뢰성 보완

- 예약 문법·UTC/KST 변환·기본 브랜치·워크플로 활성 상태·Secrets·권한은 정상임을 다시 확인함.
- 모의 전송 실패를 넣었는데도 프로그램이 정상 종료되는 문제를 재현함 → `publish_failed`와 종료 코드 1로 실패를 드러내도록 수정함.
- 오전 7:50·8:10 보완 실행과 날짜별 발송 기록 복원·저장을 추가하여 첫 실행 누락이나 확정된 실패에 재시도할 수 있게 함.
- 재시도가 무조건 재발송이 되지 않도록 완료·부분 전송·미확인 전송을 나눠 처리함. 수신 여부가 불명확하면 사람 확인이 필요함을 문서화함.
- 검수 통과 기사 0건은 안내 메시지를 보내고, 모든 수집 소스 실패는 재시도 대상 오류로 구별함.
- 기존 실제 수신은 확인했지만, 이번 보완을 적용한 실제 예약·artifact 복원·전송까지의 운영 성공은 아직 확인하지 않았음. 테스트 결과와 운영 확인을 구분함.
- 완료 후 중복 생략·부분 전송 재개·불명확한 전송 보류·0건 안내·날짜 변경·DRY_RUN 기록 보존·오류 종료 등을 포함한 테스트 **92개 통과**함.
- Workflow YAML, 세 예약 시간, shell 문법, 내장 Python 코드, 기록 파일의 초기화·복원, 안전한 ZIP 읽기, 실제 GitHub 조회 구문도 별도로 검사함. 실제 발송은 추가로 실행하지 않았음.
- [GitHub DRY_RUN 확인](https://github.com/basco-git/aiffel-work/actions/runs/50485927423)에서 초안·검수 5건과 **실제 발송 0건**, artifact 저장 성공을 확인함. 실제 저장된 ZIP도 읽어 DRY_RUN이 완료로 기록되지 않았음을 확인함.
- 저장된 실제 artifact를 사용해 동일한 복원 shell 단계를 로컬에서 실행하고 출처 검증·다운로드·파일 복원까지 확인함. 이 확인은 LLM이나 발송을 호출하지 않음.

### 2026-12-19 작업 마감과 다음 순서

- 구현·검증·실제 수신·미확인 예약 운영 결과를 구분하여 [재개 메모](NEXT_STEPS.md)에 정리함.
- 매일 07:30·07:50·08:10 예약은 유지하고, 오늘 20시 일회성 워크플로는 비활성화한 상태로 마감함.
- GitHub 내부 재시도만으로는 예약 자체의 전면 누락을 감지하지 못함을 확인함 → 다음에는 독립 감시를 검토하기로 함.
- Cloudflare Worker + Healthchecks는 무료 범위로 구성 가능한 후보이며, 아직 외부 서비스 가입·배포·연동은 하지 않았음.
- 다음 작업은 **12월 20일 예약·실제 수신·중복 생략 결과 확인 → 외부 감시 계정/설정 확인 → 제한된 재실행과 이메일 알림 설계** 순서로 진행할 예정임.

## 예약 누락 보완 진행 과정 (2026-12-20)

목표: GitHub 예약 자체가 시작되지 않아도 독립적으로 누락을 확인하고, 중복 발송을 막으면서 제한적으로 복구하며 이메일로 알림.

| 순서 | 한 일 | 확인 결과 |
|---|---|---|
| 1 | 오늘 미발행을 실행 실패와 예약 미시작으로 구분함 | 09:00 KST 기준 예약 실행·당일 artifact 모두 0건. 이후 10:17에 schedule 실행이 지연 생성된 것을 확인함. GitHub 내부 지연 원인과 어느 cron이었는지는 확인되지 않음 |
| 2 | 동일 플랫폼의 보완 예약 한계를 확인하고 독립 감시를 구성함 | Cloudflare Worker 08:40, Healthchecks 발행 마감 09:10·감시 프로그램 마감 08:50 KST로 분리함 |
| 3 | 복구 조건과 하루 최대 횟수를 제한함 | 당일 main의 LIVE 시도 0건만 대상. 실패·취소·대기·진행 중·불명확한 이력은 보류. SQLite Durable Object에 POST 전에 날짜를 기록해 하루 최대 1회 요청함 |
| 4 | 발행 완료 신호를 실제 전송·기록 보존 이후로 제한함 | `notify_completion.py`에서 당일 완료·미확인 전송 없음·전체 전송 기록 또는 0건 안내를 확인함. DRY_RUN에는 성공 신호를 보내지 않음 |
| 5 | 사용자가 외부 계정·이메일 인증·최소 권한 토큰·Secrets를 준비함 | GitHub에는 발행 check URL, Worker에는 Actions 읽기/쓰기 토큰·watchdog check URL만 저장함. 비밀값을 코드·채팅·문서에 기록하지 않음 |
| 6 | 사용자 승인으로 누락된 오늘 뉴스를 새 LIVE 실행으로 복구함 | [10:01 실행](https://github.com/basco-git/aiffel-work/actions/runs/50562516562): 52건 수집·5건 발송, artifact 완료·미확인 0건. 사용자가 실제 수신을 확인함. 이후 지연된 예약도 기록을 복원해 중복 발송 없이 종료함 |
| 7 | Worker 실연동 시험에서 드러난 두 코드 오류를 수정함 | 저장소 API 끝 `/`의 404와 Cloudflare의 `redirect=error` TypeError를 수정함. `manual`로 자동 이동을 막고 3xx는 실패로 처리함 |
| 8 | 운영 체크를 속이지 않는 읽기 전용 시험과 실행 환경 테스트를 추가함 | 임시 `/verify` 경로에서 실제 GitHub 조회·watchdog ping HTTP 성공 확인. 뉴스 재발송·복구 POST 없이 시험 후 임시 cron 삭제. Python 98개+Worker 30개=128개 테스트 통과 |
| 9 | 실제 이메일 수신을 시험함 | 별도 `email-test`에서 신호 1회 후 누락을 기다려 `DOWN` 알림이 일반 받은편지함에 도착한 것을 사용자 화면으로 확인함. 운영 check에는 가짜 성공 신호를 보내지 않음 |
| 10 | 사용자 승인으로 자동 복구를 켜고 정기 예약만 재배포함 | `RECOVERY_ENABLED=true`, cron `40 23 * * *`(KST 08:40). 배포 버전 `cc677afc-3b08-4375-98f4-14122590b259`. 활성화만으로 뉴스를 다시 발송하지 않음 |

### 현재 운영 시각과 복구 판단

| 시각(KST) | 역할 | 안전 조건 |
|---|---|---|
| 07:30 / 07:50 / 08:10 | GitHub 발행·보완 실행 | 완료 기록이 있으면 중복 생략. 부분 성공은 저장한 계획으로 처리하고 수신 불명확은 중단 |
| 08:40 | Cloudflare 확인·제한적 복구 | 당일 LIVE 시도 0건일 때만 최대 1회. POST 응답이 유실돼도 자동 반복하지 않음 |
| 08:50 | Healthchecks watchdog 마감 | Worker 조회·신호가 확인되지 않으면 이메일 알림 |
| 09:10 | Healthchecks delivery 마감 | 완료 신호가 없으면 이메일 알림. 신호 장애와 실제 미발행은 기록으로 구분해야 함 |

### 완료 범위·남은 확인

- **계획한 누락 감시·제한적 복구·이메일 알림의 구현·배포·설정은 완료함.** 실제 발행·독립 Worker 조회·완료 신호·이메일 수신도 각각 확인함.
- [10:17 KST 지연 예약](https://github.com/basco-git/aiffel-work/actions/runs/50564093649)이 실제 생성되어 성공했음.
  10:18 로그에서 당일 artifact 복원 후 **중복 발송 생략** 및 완료 ping 성공을 확인함. 따라서 오늘 예약이 영구 누락됐다고 단정하지 않음.
- **실제 예약 누락 상황의 자동 복구 POST와 다음 날 전체 운영은 미검증임.** 운영 workflow를 일부러 끄거나 기록을 지워 시험하지 않았으며, 복구의 횟수·경쟁 상태·실패 보류는 모의 테스트로 확인함.
- 다음 확인일은 **2026-12-21 KST**. 07:30 발행, 07:50·08:10 중복 생략, 08:40 Worker 실행·check 상태를 확인함. 누락되면 08:50·09:10 알림을 구분해 조사함. 이 문서가 자동으로 다음 날 확인을 수행하는 것은 아님.
- 12월 20일 HF Daily Papers는 HTTP 400으로 건너뛰었음. 다른 소스로 정상 발행했지만 해당 수집원 오류는 별도 보완 대상으로 남김.
- GitHub 전체 장애를 Cloudflare가 대신 실행하지는 못하며, Healthchecks·이메일 자체 장애까지 완전 보장하지 않음. 정상 전달을 매일 보장한다고 표현하지 않음.
- 시험용 `email-test`는 더 이상 필요 없으면 일시정지함. GitHub 토큰은 생성 화면에 표시된 만료일 **2027-03-20 전**에 갱신 여부를 확인함.
- 복구 중지는 `newsletter/watchdog/wrangler.jsonc`의 `RECOVERY_ENABLED`를 `"false"`로 바꾸고 재배포함. Durable Object 기록을 임의 삭제하지 않음.

## 회고 (예약 누락 보완)

- 같은 GitHub 예약을 세 번 두었지만 09:00까지 하나도 시작되지 않았고, 10:17에 지연 실행이 나타났음 → 재시도 횟수뿐 아니라 감시 실행의 독립성과 늦은 실행의 중복 방지가 필요함을 확인함.
- 처음 작성한 Node 모의 테스트가 API 주소 끝 `/`와 Cloudflare redirect 옵션 차이를 잡지 못했음 → 실제 workerd·SQLite Durable Object를 사용하는 테스트와 실연동 시험을 추가함.
- 모의 테스트 통과만으로 운영 완료라고 말할 수 없었음 → 실제 수신·서버 응답·기록·다음 날 정기 운영을 구분해 기록함.
- 완료 신호 누락만으로 재발송하면 중복 가능성이 있음 → GitHub 이력·일일 복구 제한·발송 기록을 함께 확인하고 불명확한 상태는 사람에게 넘기도록 함.
- 가입 링크와 화면 메뉴·이메일 시험 위치를 일부 잘못 안내했음 → 사용자의 실제 화면에 맞춰 안내를 수정하고, 별도 시험 check로 일반 받은편지함 수신까지 확인함.
- 무조건 복구보다 안전한 중단을 우선함 → 이미 LIVE 시도가 있거나 조회·전송 결과가 불확실하면 외부 자동 복구하지 않으며 이메일과 기록으로 확인하도록 함.
