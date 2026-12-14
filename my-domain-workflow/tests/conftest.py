import os
import sys
import tempfile
from pathlib import Path

# 시험이 실제 data/app.db·runs/를 건드리지 않게 app.config를 불러오기 전에 임시 경로로 돌린다
_tmp = tempfile.mkdtemp(prefix="offboarding-test-")
os.environ["DB_PATH"] = os.path.join(_tmp, "app.db")
os.environ["RUNS_DIR"] = os.path.join(_tmp, "runs")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
