# 직원 HR 문의 접수 에이전트

교안 「고객 응대 에이전트 만들기 [프로젝트]」의 나만의 라우팅 에이전트 과제입니다.
직원의 HR 문의를 주제별로 분류해, 바로 답할 수 있는 문의는 즉시 답하고 나머지는 HR 담당자가 확인한 뒤 답변하게 합니다.

**데모:** https://hr-helpdesk-agent.onrender.com

**최종 점수**(처음 보는 문의 100건, 1회 채점)

| 범주 정확도 | macro F1 | 처리 방식 정확도 | 답변 통과 |
|---|---|---|---|
| 97.9% | 0.979 | 93.0% | 87/100 |

개선 전 코드도 같은 문의에서 85/100이라 마지막 개선의 효과는 확인되지 않았습니다. 채점 뒤 피어리뷰를 받아 고친 내용은 이 점수에 넣지 않았습니다([DESIGN.md](DESIGN.md)).

## 실행 방법

```
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

먼저 `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`를 넣습니다(Python 3.13). 대화를 서버 메모리에 두므로 프로세스 1개로 실행합니다.

## 문서

- [DESIGN.md](DESIGN.md): 설계 결정과 이유
- [CLAUDE.md](CLAUDE.md): 작업 규칙(모델 역할 분담 등)
- [REPORT.md](REPORT.md): 제출 보고서
- [docs/progress.md](docs/progress.md): 진행 기록 78단계와 실패 원인 표

## 필수 6단계 현황

| 단계 | 상태 | 내용 |
|---|---|---|
| 1. 범주 정하기 | 완료 | 급여·복리후생 / 근태·휴가·휴직 / 인사제도·증명서 / 퇴사·퇴직금 / 고충·징계 / OTHER |
| 2. 평가셋 만들기 | 완료 | 조정용 `data/devset_v4.csv` 406건, holdout `data/evalset_v4.csv` 100건. 앞 단계는 `evalset.csv`, `evalset_v2.csv`, `evalset_v3.csv` |
| 3. 라우터와 넘기기 | 완료 | 라우터 8가지 비교 후 R6 선택. 넘기기는 분류와 분리한 별도 단계(`AGENT_SPEC.md`, `agent.py`) |
| 4. 범주별 처리 | 완료 | 고른 범주의 회사 규정만 읽고 답변 |
| 5. 측정과 개선 | 완료 | 조정용으로 개선한 뒤 holdout 1회 채점(`results/holdout_v4_summary.json`). 앞 단계 점수는 `holdout_summary.json`, `holdout_v2_summary.json` |
| 6. 데모 화면 | 완료 | 직원 문의 화면과 담당자 처리함 완성, PC에서 확인. 공개 주소에서도 확인 |

## 아직 GitHub에 올리지 않은 파일

- 이용 조건 미확인: `data/policy/standard_rules.md`와 `raw/`의 원본(고용노동부 표준취업규칙). 게시글 링크로 대신함
- 올리지 않음: `data/review.csv`(검토용 예전 사본, 최신은 `evalset.csv`)

## 자료 출처와 이용 조건

| 자료 | 이용 조건 |
|---|---|
| [고용노동부 노동포털 질의회시 AI친화 학습데이터](https://www.data.go.kr/data/15167750/fileData.do) | 이용허락범위 제한 없음 |
| [고용노동부고객상담센터 1350홈페이지 자주 묻는 질문](https://www.data.go.kr/data/15155341/fileData.do) | 이용허락범위 제한 없음 |
| [고용노동부 표준취업규칙(2026-02-13)](https://www.moel.go.kr/policy/policydata/view.do?bbs_seq=20260200740) | 공공누리 표시를 찾지 못함 |

## 다음 할 일

1. 위험한 실수로 나온 문의는 원문, 답변, 추천 처리를 함께 보고 사람이 확인하기
2. 필요 없는 되묻기 줄이기, 보호 내용을 빠뜨리지 않는 답변(REPORT.md 회고)
