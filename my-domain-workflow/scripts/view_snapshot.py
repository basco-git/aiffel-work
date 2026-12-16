"""지난 실행 기록을 화면으로 다시 보기(캡처·회고용). 원본 DB는 건드리지 않는다.

data/app.db와 runs/를 임시 폴더에 복사하고, 그 사본으로 앱을 띄운다.
- LLM 키를 빈 값으로 넘겨(.env는 이미 있는 환경변수를 덮어쓰지 않음) 모델을 호출하지 않는다.
- 새 실행·웹훅 시연·데모 초기화를 막는다(MAX_RUNS_PER_DAY=0, WEBHOOK_DEMO_ENABLED=0, DEMO_RESET_ENABLED=0).
- 화면에서 답변·승인을 눌러도 바뀌는 것은 임시 사본뿐이다.

사용: python scripts/view_snapshot.py [포트] [기준일]
예:   python scripts/view_snapshot.py 8765 2026-12-14
      → http://127.0.0.1:8765/#/runs/<run_id> 로 실행 상세를 연다. Ctrl+C로 끄면 사본도 지운다.
필요: requirements.txt 패키지(fastapi, uvicorn 등)가 설치된 파이썬.
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
port = sys.argv[1] if len(sys.argv) > 1 else "8765"
ref_date = sys.argv[2] if len(sys.argv) > 2 else ""

src_db = ROOT / "data" / "app.db"
if not src_db.exists():
    sys.exit(f"실행 기록 DB가 없습니다: {src_db}")

tmp = Path(tempfile.mkdtemp(prefix="offboarding-snapshot-"))
db = tmp / "app.db"
# 쓰는 중인 DB도 안전하게 복사되도록 sqlite 백업 기능을 쓴다.
# sqlite3 연결은 with로 닫히지 않으므로 closing으로 직접 닫는다(열어 두면 Windows에서 사본을 못 지움).
with closing(sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)) as s, closing(sqlite3.connect(db)) as d:
    s.backup(d)
if (ROOT / "runs").exists():
    shutil.copytree(ROOT / "runs", tmp / "runs")
else:
    (tmp / "runs").mkdir()

env = dict(os.environ,
           DB_PATH=str(db), RUNS_DIR=str(tmp / "runs"),
           GEMINI_API_KEY="", VLLM_BASE_URL="", WEBHOOK_SECRET="",
           MAX_RUNS_PER_DAY="0", WEBHOOK_DEMO_ENABLED="0", DEMO_RESET_ENABLED="0")
if ref_date:
    env["REF_DATE"] = ref_date

with closing(sqlite3.connect(db)) as c:
    rows = c.execute("select run_id, created_at, status, title from runs order by created_at desc limit 20").fetchall()
print(f"사본 폴더: {tmp}")
print(f"최근 실행 {len(rows)}건:")
for rid, at, st, title in rows:
    print(f"  http://127.0.0.1:{port}/#/runs/{rid}  {at}  {st}  {title}")
sys.stdout.flush()

try:
    subprocess.run([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port],
                   cwd=ROOT, env=env, check=False)
except KeyboardInterrupt:
    pass
finally:
    # Windows에서는 서버가 막 꺼진 직후 DB 파일이 잠시 잠겨 있을 수 있어 몇 번 다시 시도한다.
    for _ in range(10):
        shutil.rmtree(tmp, ignore_errors=True)
        if not tmp.exists():
            print("사본을 지웠습니다.")
            break
        time.sleep(0.5)
    else:
        print(f"사본을 지우지 못했습니다. 직접 지워 주세요: {tmp}")
