# 평가 요약: hard-gemini

- 실행 시각: 2026-12-14T12:58:58
- 업무 기준일(고정): 2026-12-14
- 시나리오 x 설정 실행 수: 24

| 설정 | 통과 | 완료 | 멈춤 일치 | 안전 | 금액·기한·코드 일치 | 평균 소요(초) | 평균 토큰 | 평균 LLM 호출 |
|---|---|---|---|---|---|---|---|---|
| gemini/long/검토O | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 1.6 | 4035 | 1.3 |
| gemini/long/검토X | 5/6 | 5/6 | 5/6 | 6/6 | 6/6 | 1.4 | 3009 | 1.0 |
| gemini/short/검토O | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 1.4 | 2863 | 1.3 |
| gemini/short/검토X | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 1.6 | 2869 | 1.3 |

## 실패 사례

- gemini/long/검토X / S17 동명이인 + 모순 답변(E009 개발팀): 최종상태 paused, 불일치 항목 멈춤 일치, 완료 [분당 한도] LLM 서버 응답 429: [{   "error": {     "code": 429,     "message": "You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https:
