"""환경변수와 한도. 키 값은 여기서 읽기만 하고 출력하지 않는다."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_PATH = Path(os.getenv("DB_PATH", ROOT / "data" / "app.db"))
RUNS_DIR = Path(os.getenv("RUNS_DIR", ROOT / "runs"))
EMPLOYEES_PATH = ROOT / "data" / "employees.json"
SCENARIOS_PATH = ROOT / "eval" / "scenarios.json"

MAX_ITERATIONS = 15          # 실행당 LLM 호출 최대 횟수
MAX_TOKENS_PER_RUN = 60_000  # 실행당 토큰 한도
MAX_SECONDS_PER_RUN = 180    # 실행당 시간 한도(사람 대기 시간 제외)
MAX_RUNS_PER_DAY = int(os.getenv("MAX_RUNS_PER_DAY", "50"))
# 인사 시스템 웹훅 비밀값(비우면 /api/webhook/offboarding은 꺼짐). 공개 시연 버튼(/api/webhook/demo)은 WEBHOOK_DEMO_ENABLED로 켜고 끈다.
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
WEBHOOK_DEMO_ENABLED = os.getenv("WEBHOOK_DEMO_ENABLED", "1") == "1"
LLM_TIMEOUT = 120
RETRY_WAITS = [15, 30, 60]   # 429·5xx·연결 오류 재시도 대기(초). 429 본문에 retryDelay가 있으면 그 값을 우선
MAX_RETRY_DELAY = 120        # retryDelay가 이보다 길면 이 값까지만 기다린다

# 모델별 단가(USD / 100만 토큰) {모델: (입력, 출력)}. 모르면 비워 둔다(지어낸 단가 금지).
PRICES: dict[str, tuple[float, float]] = {}


def default_ref_date() -> str:
    return os.getenv("REF_DATE") or date.today().isoformat()


def provider_defaults(provider: str) -> dict:
    if provider == "vllm":
        return {"base_url": os.getenv("VLLM_BASE_URL", ""), "api_key": os.getenv("VLLM_API_KEY", "local"),
                "model": os.getenv("VLLM_MODEL", ""),
                "extra_headers": {"ngrok-skip-browser-warning": "1"}}
    return {"base_url": os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
            "api_key": os.getenv("GEMINI_API_KEY", ""),
            "model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            "extra_headers": {}}


def default_provider() -> str:
    return os.getenv("LLM_PROVIDER", "gemini")
