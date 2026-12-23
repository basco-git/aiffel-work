# 자료 출처와 단계별 파일

[README](../README.md)로 돌아가기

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
