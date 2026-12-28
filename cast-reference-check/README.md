# 충무로 캐스팅 보드 에이전트

캐스팅 담당자가 역할·나이·성별·흥행작·수상 조건으로 배우를 찾고, 그 배우의 평판을 **누구에게 물어야 할지** 영화·드라마 그래프에서 찾습니다. 설계와 결과는 [REPORT.md](REPORT.md)에 있습니다.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
python collect_dramas.py                        # 위키백과에서 드라마 수집 (결과가 data/에 있으면 생략)
.venv/Scripts/python.exe build_graph.py         # 그래프 세 벌 만들기
.venv/Scripts/python.exe run_checks.py          # 확인 문항 30개를 전후 그래프에 넣기 (무료)
.venv/Scripts/python.exe visualize.py 고아성     # 전후 비교 그림
.venv/Scripts/python.exe build_explorer.py      # 그래프 탐색 페이지(explorer/index.html)
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m streamlit run app.py   # 데모 화면
```

그래프 탐색 페이지는 [인터넷에서 바로](https://basco-git.github.io/aiffel-work/cast-reference-check/explorer/) 볼 수 있습니다.

**에이전트와 대화**와 **질문지 만들기**만 OpenAI API를 씁니다. 캐스팅 보드, 그래프 탐색, 무료 조회는 비용이 없습니다. `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`를 넣으세요. 키가 없으면 대화는 무료 조회의 답으로, 질문지는 기본 질문으로 나옵니다.

![데모](output/demo_1.png)

자료를 처음부터 다시 만들 때는 `collect_dramas.py` → `collect_dubs.py` → `extract_ties.py` → `build_graph.py` → `collect_status.py` → `extract_roles.py` → `collect_casting.py` → `build_graph.py` → `collect_kobis.py` → `collect_kobis.py match` → `build_graph.py` → `build_explorer.py` 순서로 실행합니다. `extract_ties.py`와 `extract_roles.py`가 API를 씁니다.

자료: 과제 제공 삼중항([88chacha/cinephile-agent-data](https://github.com/88chacha/cinephile-agent-data)), 한국어 위키백과(CC BY-SA 4.0), 위키데이터(CC0), 영화진흥위원회 [KOBIS](https://www.kobis.or.kr) 박스오피스(2026-12-28 조회). 문서 판 번호는 `data/dramas.json`, `data/drama_works.json`의 `revid`에 있습니다.
