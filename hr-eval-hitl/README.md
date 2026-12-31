# PayFlow HR · 사람이 승인하는 인사평가 에이전트 (HITL)

> **50인 목적조직 스타트업(페이플로우, PayFlow)의 반기 인사평가 업무**를 대상으로,  
> AI가 객관적 기준표에 따라 기본 평가를 수행하되 **되돌릴 수 없는 최종 등급 확정·급여 반영 직전에 위험·예외 건만 멈추고 결정권자의 승인을 받는 Human-in-the-Loop(HITL) 에이전트**입니다.

| 항목 | 링크 / 주소 | 비고 |
|---|---|---|
| **GitHub 제출 저장소** | [basco-git/aiffel-work/hr-eval-hitl](https://github.com/basco-git/aiffel-work/tree/main/hr-eval-hitl) | 전체 실행 코드 · 50인 데이터셋 · 캡처 포함 |
| **설계 · 검증 보고서** | [REPORT.md](REPORT.md) | HITL 설계 · 50인×2회 검증표 · 실행 결과 · 캡처 |
| **로컬 웹 데모** | `http://127.0.0.1:8000` | 로컬 실행 시 API 호출 **무제한** (`uvicorn app:app --port 8000`) |
| **외부 접속 데모 (공유용)** | [외부 접속 터널 실행법](#4-웹-데모-실행-로컬-무제한--외부-접속-시-일-15건-제한) | `localhost.run` SSH 터널로 HTTPS URL 즉시 발급 · 외부 접속 시 **일 15건 제한 + `!` 안내** |
| **멈춤 기준 검증 실행** | [`evaluate.py`](evaluate.py) · [`data/eval_results.json`](data/eval_results.json) | 50인 × 2회 반복 검증 (채택 기준 D: 개입률 32% · 미탐 0 · 오탐 0) |

### 과제 평가기준 충족 요약

| 평가기준 | 구현 내용 및 확인 위치 |
|---|---|
| **1. 멈춤 → 사람 응답 후 재개** | 되돌릴 수 없는 최종 확정 직전 `interrupt()`로 멈추고 `Command(resume=...)`로 이어 실행 ([`agent.py`](agent.py)) |
| **2. 자동 처리 + 대기 건 보관** | 저위험 정상 건(68%)은 자동 확정, 위험 건(32%)은 `SqliteSaver`에 영구 보관(서버 재시작 후 복원 검증) |
| **3. 승인 기준 설계 및 검증** | 계산 가능한 4대 멈춤 기준 설계 + 50인×2회 개입률·미탐·오탐 비교 및 비용 분석 ([`REPORT.md`](REPORT.md#3-멈춤-기준-검증-50인--2회-반복)) |
| **4. 승인 과정 웹 데모** | 실시간 LangGraph 워크플로 구조도, 4종 응답(원안/±1수정/다시판정/반려), 감사 로그 UI ([`static/index.html`](static/index.html)) |
| **5. 설계·결과 보고서 정리** | 아키텍처, 검증표, 실행 결과, 화면 캡처 3장, 시행착오 회고 정리 ([`REPORT.md`](REPORT.md)) |

---

## 왜 이 프로젝트를 시작했는가

HR 도메인에서 실무를 경험하며 늘 고민했던 주제는 **"어떻게 하면 정말 공정한 인사평가 프로세스를 만들 수 있을까?"**였습니다.

1. **사람만의 평가가 가진 한계**: 평가의 모든 절차를 사람에게만 맡기면 후광효과, 개인적 감정, 회식 참여 여부 같은 업무 외적 편향이 개입하거나, 최종 단계에서 권력자(대표 등)의 주관으로 평가 결과가 한순간에 뒤집히는 부당한 상황이 생길 수 있습니다.
2. **AI만의 평가가 가진 한계**: 반대로 AI도 만능이 아닙니다. LLM의 판단은 확률적이며, 데이터에 기록되지 않은 시장·기업의 외부 변수, 팀 내 협업 태도, 휴직·수습 같은 특수 맥락을 놓칠 수 있습니다. 한 번 확정되어 연봉·승진·PIP에 반영되면 되돌릴 수 없는 결정이기에 AI에게 전권을 맡길 수도 없습니다.
3. **상호 견제형 HITL (적절한 개입 + 개입의 제한)**:
   - 수치로 계산되는 정량 **KPI는 코드**가, 수치 환산이 어려운 정성 **MBO/OKR·피어리뷰는 LLM**이 일관된 기준표로 기본 평가를 진행합니다.
   - 정상 범위·근거 일치 건은 **자동 확정**하고, 극단 등급(S/D)·상사 편향·1·2차 충돌·데이터 결측·예외 건만 **`interrupt`로 멈춰 사람의 개입**을 받습니다.
   - 동시에 **사람의 개입에도 코드 수준의 제한(가드레일)**을 걸어, 대표자/연봉 결정권자라 하더라도 직접 수정은 **±1단계까지만(잡플래닛 리뷰 기준 30자 이상 + LLM 사유 타당성 검증)** 허용하고, **±2단계 이상 조정은 근거를 대서 '다시 판정'을 요청**하게 만들어 사람의 자의적 개입으로 판이 뒤집히는 상황을 구조적으로 억제했습니다.

---

## 아키텍처 & 패턴 선택 이유 (PRT · Architecture Legibility)

```mermaid
flowchart LR
    A["① calc_metrics<br/>(코드 정량계산)"] --> B["② evaluate_llm<br/>(LLM 구조화판정)"]
    B --> C["③ gate<br/>(4대 멈춤기준)"]
    C -->|정상| D["④-A finalize_auto<br/>(자동 확정)"]
    C -->|위험 감지| E["④-B review<br/>(interrupt 대기)"]
    E -->|Command resume| F["⑤ validate_decision<br/>(권한·±1캡·30자↑)"]
    F -->|승인/수정 통과| G["⑥-A finalize_approved<br/>(최종 확정)"]
    F -->|다시 판정<br/>최대 2회| B
    F -->|가드레일 차단| E
    F -->|반려/상한초과| H["⑥-B hold_committee<br/>(인사위 보류)"]
```

| 설계 패턴 / 요소 | 왜 이 패턴을 골랐는가 |
|---|---|
| **코드(KPI) + LLM(OKR/리뷰) 분리** | 계산 가능한 정량 지표와 멈춤 기준을 코드에 두어 실행 간 흔들림(변동성)을 없애고, LLM은 비정형 텍스트 해석과 근거 인용에만 집중하도록 역할 분리 |
| **조건부 라우팅 (`gate`)** | 모든 건을 사람이 보면 자동화 의미가 퇴색되므로, 4대 위험 기준에 걸린 32%(16/50명)만 멈추고 68%(34/50명)는 자동 확정 |
| **`review` 노드 순수화 (`interrupt` 전용)** | LangGraph는 재개(`Command(resume=...)`) 시 멈춘 노드를 처음부터 재실행하므로, LLM 호출과 외부 반영을 `review` 밖에 분리해 중복 호출·판정 불일치 원천 차단 |
| **재판정 루프 + 상한(`MAX_RE_EVAL=2`)** | ±2단계 이상 변경 시 직접 덮어쓰기 대신 보완 근거를 넣어 LLM이 기준표대로 재판정하게 하되, 무한 루프 방지를 위해 2회 초과 시 인사위원회 보류 이관 |
| **`SqliteSaver` 파일 체크포인터** | 서버를 재시작해도 승인 대기 건(`snap.next`)이 사라지지 않고 그대로 복원되어 이어서 처리 가능 |

---

## 성능 검증 요약 (PRT · Measurability)

정답(`should_stop`)이 라벨링된 **50인 스타트업 데이터셋(`data/employees.json`, 멈춤 정답 16명 / 자동 34명)**에 대해 Claude(`claude-haiku-4-5-20251001`, `temperature=0`)로 **2회 반복 실행(`evaluate.py`)**하여 개선 전·후를 비교했습니다.

| 멈춤 기준 조합 | 개입률 | 미탐 (FN) | 오탐 (FP) | 정확도 | 비고 |
|---|---:|---:|---:|---:|---|
| **개선 전 (기준 A)**: 극단 등급(S/D)만 | 6/50 (12.0%) | **10건** | 0건 | 80.0% | 상사 편향·충돌·결측·예외 미탐 |
| 기준 B: 극단 + 평가자 충돌·편향 | 12/50 (24.0%) | 4건 | 0건 | 92.0% | 결측·수습·휴직 미탐 |
| 기준 C: 극단 + 충돌·편향 + 결측·AI불확실 | 15/50 (30.0%) | 1건 | 0건 | 98.0% | 수습 예외 1건 미탐 |
| **개선 후 (기준 D · 채택)**: 4대 기준 전체 | **16/50 (32.0%)** | **0건** | **0건** | **100.0%** | **Run 1 vs Run 2 변동성 0/50건** |
| 대조군 (기준 E): 4대 기준 + A/C까지 멈춤 | 25/50 (50.0%) | 0건 | **9건** | 82.0% | 과잉 개입으로 검토 피로 증가 |

---

## 견고성 & 폭주 방지 장치 (PRT · Robustness)

- **그래프 폭주 방지**: `RECURSION_LIMIT = 20`, 다시 판정 횟수 상한 `MAX_RE_EVAL = 2` (초과 시 자동 `hold_committee` 종료)
- **LLM 호출 안전장치**: `timeout=60`, `max_retries=3`, `EvalJudgment.okr_score` Pydantic `0~100` 안전 클램핑(`@field_validator`)
- **공정성 가드레일 (이상 입력 방어)**:
  - 일반 1·2차 평가자 권한으로 승인 시도 → 즉시 차단
  - AI 등급 대비 ±2단계 이상 직접 수정 시도 → 즉시 차단 및 '다시 판정' 안내
  - 30자 미만 짧은 사유 또는 비객관적 사유("그냥", "회식 불참" 등) → 코드·LLM 이중 검증으로 반려 및 감사 로그 기록
- **외부 접속 횟수 제한 (Rate Limit)**:
  - **로컬 접속 (`127.0.0.1` / `localhost`)**: API 호출 **무제한**
  - **외부 접속 (터널·배포 URL)**: 일일 LLM 평가 횟수 제한 (`EXTERNAL_DAILY_EVAL_LIMIT=15`, 초과 시 HTTP 429 안내, 기존 대기 건 승인·반려는 제한 없이 가능)
- **중복 실행 방지**: 이미 평가된 직원은 자동 건너뜀 처리 (재실행 시 `[데모 초기화]` 사용)

---

## AI와 함께 개발하며 겪은 시행착오 & 작업 추적성 (PRT · Traceability)

1. **초기 설계 피벗 (모든 건 멈춤 → 조건부 HITL + 상호 견제)**: 처음에는 모든 단계에서 사람이 직접 점수를 입력하는 구조로 구상했으나, *"모든 건을 확인하면 자동화 의미가 없다"*는 과제 핵심과 *"사람의 부당한 결정도 막고 싶다"*는 도메인 문제의식을 결합해 **코드+LLM 기본 평가 + 4대 위험 기준 조건부 HITL + ±1단계/30자 가드레일**로 전환했습니다.
2. **Pydantic `okr_score > 100` 검증 오류 해결**: 50인 배치 검증 중 S등급 초고성과자에게 LLM이 `okr_score=105`를 반환해 파이프라인이 중단되는 이슈를 발견했고, `EvalJudgment`에 `@field_validator` 클램핑(`0~100`)을 추가해 해결했습니다.
3. **사용자 관점 UX 전면 개편**: 초기 대시보드에서 실행·대기·완료·로그가 섞여 *"무엇을 컨트롤해야 할지 모르겠다"*는 문제를 직접 확인하고, **3단계 흐름 바 · 사용 가이드 모달 · 4개 전용 탭 분리 · 14개 팀 원클릭 칩 · 결정권자 컨트롤 패널 최상단 배치 · 실시간 LangGraph 워크플로 SVG 구조도**로 재설계했습니다.
4. **브라우저 캐시 및 중복 실행 보완**: `GET /`에 `Cache-Control: no-store` 헤더를 적용하고, 기실행 직원 중복 방지 및 외부 접속 일일 Rate Limit을 추가했습니다.

---

## 실행 방법

### 1. 환경 설정 및 패키지 설치

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. API 키 설정 (`.env`)

```bash
cp .env.example .env
```

```env
ANTHROPIC_API_KEY=your-anthropic-api-key
ANTHROPIC_MODEL=claude-haiku-4-5-20251001
OPENAI_API_KEY=your-openai-api-key
OPENAI_MODEL=gpt-4o-mini
LLM_PROVIDER=anthropic
EXTERNAL_DAILY_EVAL_LIMIT=15
```

### 3. 50인 멈춤 기준 검증 실행

```bash
python evaluate.py
```

### 4. 웹 데모 실행 (로컬 무제한 / 외부 접속 시 일 15건 제한)

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

- **로컬 접속 (무제한)**: `http://127.0.0.1:8000`
- **외부 접속 URL 공유 (피어리뷰용 터널)**:
  ```bash
  ssh -o StrictHostKeyChecking=no -R 80:127.0.0.1:8000 nokey@localhost.run
  ```
  *(외부 접속 URL로 들어오면 상단에 `외부 체험 모드 · 잔여 N/15건` 배지가 자동으로 표시됩니다.)*

---

## 프로젝트 구조

```text
hr-eval-hitl/
├── agent.py                  # LangGraph HITL 그래프, 공정성 가드레일, SqliteSaver, 감사로그
├── app.py                    # FastAPI 웹 데모 서버, 외부 Rate Limit, 중복 실행 방지
├── evaluate.py               # 50인 × 2회 반복 멈춤 기준 검증 스크립트 (개입률·미탐·오탐)
├── scripts/
│   └── generate_dataset.py   # 50인 스타트업 조직도 및 가상 인사평가 데이터 생성기
├── data/
│   ├── employees.json        # 50인 상세 평가 데이터 (정답 라벨 포함)
│   ├── evalset.csv           # 50인 검증 요약 CSV
│   └── eval_results.json     # evaluate.py 2회 반복 실행 결과
├── static/
│   └── index.html            # 웹 데모 UI (실시간 LangGraph 구조도, 사용 가이드, 4개 전용 탭)
├── docs/images/              # REPORT.md용 웹 데모 화면 캡처
├── requirements.txt
├── .env.example
├── README.md
└── REPORT.md
```
