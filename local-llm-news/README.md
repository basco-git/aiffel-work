# 로컬 LLM 데일리 (뉴스레터 에이전트)

로컬 LLM에 관심 있는 AIFFEL 학우들에게 새 오픈 모델, 실행 도구 업데이트, 성능 평가, **"내 환경(노트북 CPU 16GB·Colab T4·Mac)에서 돌아갈까?"**를 매일 아침 Discord로 보내는 LangGraph 에이전트입니다.

- **보고서(제출물): [REPORT.md](REPORT.md)** — 분야와 독자, 소스 채택표, 선별 방법, 구조도, 실행 기록, 회고
- **피어리뷰 발표 장표: [로컬 LLM 데일리 피어리뷰 발표](https://claude.ai/artifact/VANJMu54abKxBWmGijqGTk)** — 9장(무엇을·기획·구조·공들인 부분·실패 경로·시행착오·프롬프트·숫자와 한계)
- 코드: [newsletter.py](newsletter.py) · 시험: [test_flow.py](test_flow.py) · 소스 점검: [source_check.py](source_check.py)
- 자동 실행: [../.github/workflows/local-llm-news.yml](../.github/workflows/local-llm-news.yml) (매일 08:00 KST)

## 로컬 LLM 데일리 진행 과정

목표: 수집 → 선별 → 요약 → 검수 → 발송 흐름을 지키는 뉴스레터 에이전트를 LangGraph로 만들고 당일(12-21) 제출하기.

| 순서 | 한 일 | 결과 |
|---|---|---|
| 1 | 교안 검토와 인터뷰로 분야·독자·기준 환경 정함 | 독자 문장, 기준 환경 3개, 선별·검수 방식 결정 |
| 2 | 후보 소스를 실제로 받아 점검(`source_check.py`) | 소식 7곳 채택. 리더보드 10곳 중 8곳 제외(Cloudflare 차단, JS 전용, 갱신 중단) → [source_check.csv](docs/source_check.csv) |
| 3 | 사용자가 추가로 준 소스 점검 | 아카라이브 로컬 채널 채택, OrcaRouter 보류, Threads 제외 |
| 4 | LangGraph 6개 노드 구현, 발송 없이 첫 실행 | 110초에 끝까지 실행됐으나 검수 통과 1/4 |
| 5 | 탈락 사유 분석 후 수정(인용문 비교, 도구 소식 환경 판정, 후보에 파라미터 수 추가) | 통과 4/4 |
| 6 | 결과물을 직접 읽고 환경 판정 오류 발견 → 판정을 코드 공식으로 바꿈 | MoE 95B "Colab 가능" 오판 → "어려움(약 57GB)" |
| 7 | 일부러 틀린 요약을 넣는 시험(`--inject-error`) | 코드 검사와 LLM 대조가 둘 다 "37.5배" 문장을 잡음 → 다시 쓴 뒤 통과 |
| 8 | 예외 경로 시험(`test_flow.py`) | 기준 낮춰 채우기, "오늘은 새소식이 없어요." 발행 확인 → [출력](docs/test_flow_output.txt) |
| 9 | 개인 Discord 채널로 실제 발송 4회 | 최종 11:39 실행: 소식 4건 발송, 종료 코드 0, 104초 |
| 10 | GitHub Secrets 등록, 매일 08:00 워크플로 작성 | `LOCAL_LLM_NEWS_WEBHOOK_URL`, `AA_API_KEY` 추가 |
| 11 | 두 Discord 채널(개인·기존) 동시 발송 추가 | 14:34 Actions 실행에서 `채널 1/2`·`채널 2/2` 각각 소식 4건 발송, 시험 5개 통과 |
| 12 | GitHub 예약이 2시간 넘게 늦는 문제 발견 → Cloudflare Worker로 08:00 정시 요청, GitHub 예약은 05:00 예비 + 중복 방지 | 임시 예약 14:42 → 14:42:54 실행 생성, 이미 발송한 날이라 건너뜀 확인 → [trigger/](trigger/README.md) |

## 회고 (로컬 LLM 데일리)

- 리더보드는 대부분 자동으로 가져올 수 없었음(Cloudflare 차단, 자바스크립트 전용, 갱신 중단) → 모델 카드(제조사 발표)와 Artificial Analysis 무료 API를 조합함
- Artificial Analysis의 `/language/models`가 Pro 전용(403)이었음 → 문서의 무료 경로 `/models/free`로 바꿔 812개 모델을 받음
- 검수를 통과한 결과물에도 환경 판정 오류가 있었음 → 로그만 보지 않고 발행본을 직접 읽어야 찾을 수 있었음
- 출처 표시·숫자 형태·환경 판정은 LLM에게 여러 번 지시해도 같은 실수를 반복했음 → 정답이 정해진 항목은 코드가 정하고, LLM 검수는 과장·왜곡처럼 해석이 필요한 항목에만 씀
- 한 번 고친 코드가 새 오탐을 만든 적이 있음(반올림한 27.0 ≠ 근거의 27) → 고칠 때마다 시험 파일에 사례를 추가함
- GitHub 예약 실행은 정시를 보장하지 않았음(12:37 예약이 2시간 넘게 시작 안 함) → 정시 요청은 외부 Worker에 맡기고, 중복 발송은 "오늘 이미 보냈는지" 확인으로 막음
- 다음에는 단위 변환("1M" ↔ "100만") 오탐, 크기별 모델의 크기 정보 누락, OrcaRouter 통합 랭킹 연동을 고치고 싶음
