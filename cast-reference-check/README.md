# 충무로 캐스팅 보드 에이전트

캐스팅 담당자가 역할·나이·성별·흥행작·수상 조건으로 배우를 찾고, 그 배우의 평판을 **누구에게 물어야 할지** 영화·드라마 그래프에서 찾습니다.

- **공개 데모:** https://casting-board-agent.onrender.com
- **그래프 탐색 페이지:** https://basco-git.github.io/aiffel-work/cast-reference-check/explorer/
- **제출 보고서:** [REPORT.md](REPORT.md)

공개 데모는 무료 서버라 한동안 쓰지 않으면 첫 화면이 늦게 뜰 수 있습니다. AI 대화는 한 사람당 10회, 하루 100회까지이고, 횟수를 넘거나 AI를 쓸 수 없으면 무료 조회로 답합니다. 보드는 서버에 저장되지 않으니 필요하면 내려받으세요.

![캐스팅 보드](output/demo_1.png)

## 할 수 있는 일

| 화면 | 내용 | AI 비용 |
| --- | --- | --- |
| 캐스팅 보드 | 조건으로 후보를 찾아 검토 → 평판조회 → 제안 → 확정으로 관리 | 없음 |
| 에이전트와 대화 | "북한 사람 역할을 한 배우는?" → "그럼 송강호 평판은 누구한테?"처럼 이어서 질문 | 있음 |
| 전체 그래프 탐색 | 출연, 수상, 장르, 배경 장소, 제작사 등 관계 14종 검색 | 없음 |
| 그래프 전후 비교 | 스키마를 바꾸기 전과 후를 같은 조건으로 비교 | 없음 |
| 무료 조회 | AI 없이 코드로만 답함. 질문지 만들기만 AI를 씀 | 질문지만 |

**평판조회 기준 바꾸기**에서 언제 함께 일한 사람까지 물을지, 몇 년이 지나면 점수를 절반으로 볼지, 특별출연을 얼마나 인정할지 정합니다.

실제 평판은 만들어 내지 않습니다. 누구에게 왜 물을지까지만 답하며, 평판조회는 후보자의 동의를 받은 뒤 진행해야 합니다.

## 결과

| 확인 문항 30개 | 바꾸기 전 | 스키마만 변경 | 자료까지 추가 |
| --- | ---: | ---: | ---: |
| 맞음 | 14 | 19 | 28 |
| 일부 맞음 | 2 | 0 | 2 |
| 틀림 | 14 | 11 | 0 |

28개는 약점을 고친 뒤의 점수입니다. 처음 보는 질문 10개를 대화형 에이전트에 따로 넣은 첫 결과는 맞음 7, 일부 맞음 3, 틀림 0이었습니다.

## 실행 방법

Windows 기준입니다. 수집한 자료와 그래프가 저장소에 들어 있어 바로 실행됩니다.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python.exe -m streamlit run app.py   # 데모 화면
```

AI 대화와 질문지 만들기를 쓰려면 `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`를 넣습니다. 키가 없어도 나머지는 모두 동작합니다.

<details>
<summary>시험, 문항 확인, 자료 다시 만들기</summary>

```bash
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe run_checks.py          # 확인 문항 30개를 세 그래프에 넣기
.venv/Scripts/python.exe visualize.py 고아성     # 전후 비교 그림
.venv/Scripts/python.exe build_graph.py         # 그래프 세 벌 만들기
.venv/Scripts/python.exe build_explorer.py      # 그래프 탐색 페이지
```

자료를 처음부터 모을 때는 `collect_dramas.py` → `collect_dubs.py` → `extract_ties.py` → `build_graph.py` → `collect_status.py` → `extract_roles.py` → `collect_casting.py` → `build_graph.py` → `collect_kobis.py` → `collect_kobis.py match` → `build_graph.py` → `build_explorer.py` 순서로 실행합니다. `extract_ties.py`와 `extract_roles.py`가 AI를 씁니다.

</details>

## 자료

과제 제공 삼중항([88chacha/cinephile-agent-data](https://github.com/88chacha/cinephile-agent-data)), 한국어 위키백과(CC BY-SA 4.0), 위키데이터(CC0), 영화진흥위원회 [KOBIS](https://www.kobis.or.kr) 박스오피스(2026-12-28 조회)를 썼습니다. 위키백과 문서 판 번호는 `data/dramas.json`, `data/drama_works.json`의 `revid`에 있습니다.

## 진행 과정

목표: 영화 그래프로 캐스팅 담당자가 후보를 찾고 평판을 물을 사람까지 알게 한다. (2026-12-28)

| 순서 | 한 일 | 결과 |
| --- | --- | --- |
| 1 | 주제를 '평판조회'로 정하고 감독·동료 관계를 더함 | 평판을 물을 사람과 소개 경로를 찾음 |
| 2 | 드라마를 모으고 같은 이름을 감독·제작사·연도로 확정 | 드라마 265편, 중복 작품 8묶음 정리 |
| 3 | 원문에서 추천·발탁 기록과 맡은 역할을 다시 추출 | 인연 17쌍, 역할로 배우 찾기 가능 |
| 4 | 나이·성별·흥행·수상을 연결해 캐스팅 보드로 넓힘 | 조건 검색, 대화형 에이전트, 그래프 탐색 페이지 |
| 5 | 더빙 성우가 동료로 이어진 오류를 고침 | 잘못된 동료 관계 1,177개 제거 |
| 6 | KOBIS로 관객 수와 나이를 보완 | 관객 수 61편 → 210편 |
| 7 | 처음 보는 질문으로 채점하고 공개 배포 | 약점 2건 수정, 데모와 탐색 페이지 공개 |

## 회고

- 첫 제출본에 일본판 더빙 성우가 동료 배우로 섞여 있었음 → "이순신 역은 누가 했어?"의 답을 읽다가 찾아 고침. 시험 통과만으로는 자료의 오류를 알 수 없었음
- 이름이 같은 배우 이병헌과 이병헌 감독이 한 사람으로 묶여 있었음 → 이름만으로 합치지 않고 원문의 근거가 있을 때만 이음
- 함께한 편수만으로는 순위가 갈리지 않았음 → 출연진 수와 지난 햇수로 친밀도를 계산함. 기준값은 가정이라 화면에서 바꿀 수 있게 함
- 문항 점수는 약점을 고친 뒤라 높게 나옴 → 처음 보는 질문으로 다시 채점하니 부족한 점 3건이 드러남. 다음에는 새 질문을 처음부터 따로 떼어 둘 것
- 송강호와 이병헌이 함께 나온 《밀정》처럼 빠진 출연 기록이 남아 있음 → KOBIS 출연진으로 채우는 것이 다음 할 일
