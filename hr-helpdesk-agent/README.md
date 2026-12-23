# 직원 HR 문의 접수 에이전트

직원의 HR 문의를 6개 범주로 나눠, 회사 규정으로 답할 수 있으면 바로 답하고 사람이 조치할 일은 HR 담당자에게 넘깁니다. 회사 규정은 과제용으로 만든 가상 규정입니다.

**데모:** https://hr-helpdesk-agent.onrender.com

<img src="images/04_handoff.png" alt="담당자에게 넘기는 답변 화면" width="640">

## 점수

처음 보는 문의 100건으로 한 번 채점했습니다. 자세한 비교와 실패 원인은 [REPORT.md](REPORT.md)에 있습니다.

| 범주 정확도 | macro F1 | 처리 방식 정확도 | 답변 통과 |
|---|---|---|---|
| 97.9% | 0.979 | 93.0% | 87/100 |

채점 뒤 피어리뷰를 받아 고친 내용은 점수에 넣지 않았습니다.

## 실행 방법

Python 3.13이 필요합니다. `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`를 넣은 뒤 실행합니다.

```
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

## AI 연결 바꾸기

화면의 **AI 연결**에서 답을 만드는 AI를 바꿉니다. 바꾼 사람의 브라우저에만 적용되고 2시간 뒤 지워집니다.

- **내 OpenAI 키:** 키를 넣습니다.
- **로컬 LLM:** [코랩 노트북](colab/local_llm.ipynb)을 실행해 나온 주소와 모델 이름을 넣습니다. 점수는 기본 모델(gpt-6-luna)로 잰 것이라 다른 모델에서는 달라집니다.
- **모든 방문자의 기본 키:** 서버의 `OPENAI_API_KEY` 환경변수를 바꿉니다(PC는 `.env`, 데모는 Render 대시보드).

## 문서

| 문서 | 내용 |
|---|---|
| [REPORT.md](REPORT.md) | 제출 보고서: 범주 설계, 점수, 구조도, 화면, 회고 |
| [DESIGN.md](DESIGN.md) | 설계 결정과 이유, 피어리뷰 뒤 수정 |
| [docs/progress.md](docs/progress.md) | 진행 기록과 실패 원인 표 |
| [docs/data_sources.md](docs/data_sources.md) | 자료 출처, 과제 6단계별 파일 |

## 다음 할 일

- 코랩의 로컬 LLM으로 실제 답변 품질과 속도 재기
- 필요 없는 되묻기 줄이기, 보호 내용을 빠뜨리지 않는 답변
