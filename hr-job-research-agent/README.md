# 🧭 글로벌 직무·역량 딥리서치 에이전트 팀 (`hr-job-research-agent`)

> **LangGraph 오케스트레이터-워커(Orchestrator-Worker) 패턴**으로 글로벌 권역·직무표준(미국 O*NET · 유럽 ESCO · 일본 · 한국 NCS) 및 기업 규모(빅테크 · 대기업 · 스타트업)별 직무를 병렬 리서치하고, **코드 기반 품질 점검**을 거쳐 **공통 기준 표준 직무기술표(JD·역량 매트릭스)**를 생성하는 에이전트 팀 프로젝트입니다.

- **🚀 외부 실시간 데모 (Streamlit Cloud · 시간당 5회 한도 적용)**: **[https://aiffel-work-ukncuwxokcrh9gw4w8daxe.streamlit.app/](https://aiffel-work-ukncuwxokcrh9gw4w8daxe.streamlit.app/)**
- **🌐 정적 리플레이 데모 (GitHub Pages · 무제한 열람)**: **[https://basco-git.github.io/aiffel-work/hr-job-research-agent/](https://basco-git.github.io/aiffel-work/hr-job-research-agent/)**
- **📄 상세 분석 보고서**: [REPORT.md](REPORT.md)

---

## 핵심 기능 및 아키텍처

```mermaid
flowchart LR
    U[사용자 입력<br/>직무명 + 비교 축 선택] --> P["① plan (gpt-4o)<br/>1~4개 과제 동적 분할"]
    P -->|"Send() 병렬 실행"| W["② researcher x N (gpt-4o-mini)<br/>Tavily 검색 ≤ 4회 → 구조화 원고"]
    W --> R["③ review (Python 코드 점검)<br/>필수 항목 · 출처 실존 · 해외 출처 체크"]
    R -->|"미달 워커만 최대 1회 재작업"| W
    R -->|"통과 또는 상한 도달"| S["④ synthesize (gpt-4o)<br/>표준 직무기술표 + 비교 매트릭스<br/>+ link_citations() 출처 검증"]
```

- **HR 실무형 5가지 조사 모드 + 다중 선택(복합 비교)**:
  1. **글로벌 권역·표준 비교** (미국 O*NET · 유럽 ESCO · 일본 · 한국 NCS)
  2. **기업 규모별 비교** (글로벌 빅테크 · 국내 대기업 · 스타트업 · 외국계)
  3. **연차·레벨별 통비교 (Career Ladder)** — Junior / Mid / Senior / Lead 레벨별 워커를 병렬 배정해 승진·역량 래더 표 생성
  4. **다중 직무 일괄 리포트 (Multi-Role)** — **8개 대직군 64개 글로벌 직무 카탈로그**(카테고리 필터·키워드 검색·직접 추가 지원)에서 필요한 직무(최대 4개)를 체크하면 직무별 워커가 동시 딥리서치해 통합 직무기술서 & R&R 비교 매트릭스 생성
  5. **단일 직무 빠른 생성** — 한국 시장 기준 단일 직무 표준 JD 생성
  - *(2개 이상 방식을 복수 선택하면 핵심 축으로 워커를 병렬 분할하고 보조 관점까지 통합 비교)*
  - **글로벌 신생 직무 실전 검증 완료**: 국내 기준 파악이 어려운 최신 직군 **FDE · ADE · MLOps · LLMOps** 일괄 테스트에서 직무별 정의·스킬·KPI·R&R 비교 정상 도출 확인
- **속도 최적화 & 운영 안정화**:
  - 워커 내부 **병렬 도구 호출(parallel tool calls)** 유도, 에이전트 인스턴스 캐싱(`_AGENT_CACHE`), 사이드바 **⚡ 빠른 모드(검색 2회·결과 3건)** / **🔬 심층 모드(검색 4회·결과 5건)** 선택 지원
  - 외부 배포는 서버 공용 **시간당 5회 · 일일 20회 호출 제한**, 로컬(`.env` `DISABLE_RATE_LIMIT=1`)은 **무제한 모드** 분리 운영
- **진짜 동적 태스크 분할 (`Send`)**: 단일 직무 요청은 워커 1명, 기업 규모 비교는 3명, 글로벌 4개국 비교는 4명으로 코디네이터가 입력을 보고 동적으로 분할합니다.
- **코드 기반 품질 점검 & 핀포인트 재작업**: LLM 감상평이 아니라 파이썬 코드로 필수 6개 필드·미검증 URL(환각 출처)·해외 1차 출처를 검증해 **미달된 워커만 최대 1회 재작업**합니다.
- **작동 패턴 시각화 데모**: 워커별 시작·종료 시각을 기록해 **병렬 실행 타임라인 간트 차트**와 **실시간 스트리밍 진행 로그**, **단일 에이전트 비교 대시보드**를 제공합니다.

---

## 데모 화면 미리보기

### 1) 간편 직무 입력 & 실시간 패턴 데모
![실시간 패턴 데모](output/demo_live.png)

### 2) 오케스트레이터 분할 · 워커 병렬 타임라인 · 코드 점검 · 단일 에이전트 비교
![비교 및 패턴 시각화 대시보드](output/demo_compare.png)

---

## 빠른 실행 방법

### 1. 환경 설정
```bash
cd hr-job-research-agent
pip install -r requirements.txt
cp .env.example .env
# .env 파일에 OPENAI_API_KEY, TAVILY_API_KEY 입력
```

### 2. Streamlit 데모 실행 (로컬 / 외부 클라우드 100% 동일 UI)
```bash
streamlit run app.py
```
- **🚀 실시간 패턴 데모**: 직무명만 입력해 LangGraph 4단계 실시간 스트리밍 실행 (단일 에이전트 동시 비교 가능)
- **📊 단일 에이전트 비교 실험 결과**: 이미 저장된 `output/comparison_results.json`을 불러와 API 크레딧 소모 없이 병렬 타임라인과 비교표 시연 가능
- **외부 배포 비용 보호 (Rate Limit)**: 서버 전체 공용 호출 한도가 기본 적용되어 있습니다 (`MAX_RUNS_PER_HOUR=5`, `MAX_RUNS_PER_DAY=20`).

### 3. 외부 실시간 배포 (Streamlit Community Cloud / Render)
- **Streamlit Community Cloud (가장 빠름, 무료)**:
  1. [share.streamlit.io](https://share.streamlit.io) → **Create app** → Repository: `basco-git/aiffel-work`, Branch: `main`, Main file path: `hr-job-research-agent/app.py`
  2. **Advanced settings → Secrets**에 `.env.example`과 동일한 키(`OPENAI_API_KEY`, `TAVILY_API_KEY`)와 호출 제한(`MAX_RUNS_PER_HOUR`, `MAX_RUNS_PER_DAY`)을 입력한 뒤 Deploy를 클릭합니다.
- **Render (Blueprint)**: 상위 `render.yaml`에 `hr-job-research-agent` 서비스가 등록되어 있으며, Render 대시보드에서 `OPENAI_API_KEY`, `TAVILY_API_KEY`만 입력하면 동일 UI로 배포됩니다.

### 3. 비교 실험 재실행 (CLI)
```bash
python compare.py --runs 2
```

---

## 프로젝트 파일 구조

```text
hr-job-research-agent/
├── data/
│   └── inputs.json           # 테스트 입력 3종 (단순 1 + 글로벌 1 + 기업규모 1) 및 사람 기준 분업안
├── graph.py                  # LangGraph 4노드(plan · researcher · review · synthesize) + 코드 점검
├── baseline.py               # 동일 모델·도구·검색 예산의 단일 에이전트 대조군
├── compare.py                # 입력 3종 × 2회 반복 비교 및 정량 지표 계산
├── app.py                    # Streamlit 데모 화면 (간편 입력 · 실시간 스트리밍 · 병렬 간트 차트)
├── output/                   # 비교 실험 JSON, 마크다운 산출물 6종, 데모 캡처 2장
├── requirements.txt
├── .env.example
├── README.md
└── REPORT.md                 # 상세 설계·비교 분석·회고 보고서
```

---

## 프로젝트 요건 충족 체크리스트

| 평가 기준 | 구현 내용 | 확인 위치 |
| --- | --- | --- |
| **엔드투엔드 구동 및 완결성** | 입력 → LangGraph 4단계 실행 → 워커별 과제·결과·병렬 타임라인 시각화, 전체 실행 코드 및 캡처 포함 | [app.py](app.py), [REPORT.md](REPORT.md) |
| **분업 구조 설계의 타당성** | 판별 질문 3개 근거 답변, 2단계 분업 구조 표, `Send()` 병렬 실행, 검색(4회)·재작업(1회)·워커(4명) 코드 상한 | [graph.py](graph.py), [REPORT.md](REPORT.md) |
| **단일 에이전트 비교와 판단** | 동일 모델·도구·검색 예산으로 입력 3종 × 2회 비교, 지표 5개 선정 이유 및 결과물 직접 열독 후 솔직한 장단점 판단 | [baseline.py](baseline.py), [compare.py](compare.py), [REPORT.md](REPORT.md) |

자세한 설계 근거와 실험 분석은 **[REPORT.md](REPORT.md)**를 참고해 주세요.
