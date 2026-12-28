# 충무로 평판조회 에이전트 (진행 중)

캐스팅 담당자가 후보의 평판을 **누구에게 물어야 할지** 영화·드라마 그래프에서 찾습니다. 진행 내용은 [REPORT.md](REPORT.md)에 있습니다.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
python collect_dramas.py                        # 위키백과에서 드라마 수집 (결과가 data/에 있으면 생략)
.venv/Scripts/python.exe build_graph.py         # 그래프 세 벌 만들기
.venv/Scripts/python.exe visualize.py 고아성     # 전후 비교 그림
.venv/Scripts/python.exe -m pytest -q
```

자료: 과제 제공 삼중항([88chacha/cinephile-agent-data](https://github.com/88chacha/cinephile-agent-data)), 한국어 위키백과(CC BY-SA 4.0). 문서 판 번호는 `data/dramas.json`, `data/drama_works.json`의 `revid`에 있습니다.
