"""방문자가 바꾼 AI 연결: 자기 OpenAI 키 또는 코랩 등에서 돌리는 로컬 LLM 주소.

- 연결은 contextvar로 그 요청에만 적용한다. 값이 없으면 서버의 기본 키를 쓴다(llm.py, router.py).
- 서버의 기본 키는 바꾼 주소로 보내지 않는다. 바꾼 연결의 키·문의·답은 파일이나 로그에 남기지 않는다.
- 공개 서버가 내부망 주소를 대신 부르지 않도록, 정해진 터널 서비스의 https 주소만 받는다.
  PC에서 혼자 쓸 때만 LLM_ALLOW_LOCAL=1로 localhost를 허용한다.
"""
import json
import os
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
import openai
from pydantic import BaseModel, ValidationError

TUNNELS = ("trycloudflare.com", "ngrok-free.app", "ngrok-free.dev", "ngrok.app")
ALLOW_LOCAL = os.getenv("LLM_ALLOW_LOCAL") == "1"
OPENAI_URL = "https://api.openai.com/v1"
DEADLINE = 95            # 한 번 부를 때 기다리는 시간(초). Cloudflare 임시 주소가 약 100초에 끊는다
MAX_RESPONSE = 1_000_000  # 응답 크기 상한(바이트)

current = ContextVar("connection", default=None)


class Problem(Exception):
    """화면에 그대로 보여도 되는 안내. 키와 응답 원문을 넣지 않는다."""


@dataclass
class Connection:
    mode: str                      # "openai" | "local"
    model: str
    key: str = field(default="", repr=False)
    base: str = ""

    def view(self):
        return {"mode": self.mode, "model": self.model, "key_tail": self.key[-4:] if self.key else "",
                "url": self.base}


def make(mode, key="", url="", model="", default_model=""):
    key, model = key.strip(), model.strip()
    if key and not re.fullmatch(r"[\x21-\x7e]{8,300}", key):
        raise Problem("API 키 형식이 올바르지 않습니다. 빈칸 없이 다시 붙여 넣어 주세요.")
    if model and not re.fullmatch(r"[A-Za-z0-9._:/@-]{1,120}", model):
        raise Problem("모델 이름은 영문, 숫자와 . _ : / @ - 만 쓸 수 있습니다.")
    if mode == "openai":
        if not key:
            raise Problem("OpenAI API 키를 입력해 주세요.")
        return Connection("openai", model or default_model, key, OPENAI_URL)
    if mode == "local":
        if not model:
            raise Problem("모델 이름을 입력해 주세요. 예: gemma3:12b")
        return Connection("local", model, key, local_base(url))
    raise Problem("연결 방식을 골라 주세요.")


def local_base(url):
    try:
        u = urlsplit(url.strip())
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        raise Problem("주소 형식이 올바르지 않습니다.") from None
    if u.username is not None or u.password is not None or u.query or u.fragment:
        raise Problem("주소에는 아이디, 비밀번호, ?, #을 넣을 수 없습니다.")
    if u.path.rstrip("/") not in ("", "/v1", "/v1/chat/completions"):
        raise Problem("주소는 /v1까지만 적어 주세요.")
    if ALLOW_LOCAL and u.scheme in ("http", "https") and host in ("localhost", "127.0.0.1"):
        return f"{u.scheme}://{host}" + (f":{port}" if port else "") + "/v1"
    if u.scheme == "https" and port in (None, 443) and re.fullmatch(r"[a-z0-9.-]+", host) \
            and any(host.endswith("." + t) for t in TUNNELS):
        return f"https://{host}/v1"
    raise Problem("https로 시작하는 코랩 터널 주소만 쓸 수 있습니다(" + ", ".join(TUNNELS) + ").")


# ---------------------------------------------------------------- 호출
def parse(conn, system, user, schema):
    """llm.parse·router.parse와 같은 모양으로 돌려준다. 저장하지 않고 서버 비용에도 넣지 않는다."""
    started = time.time()
    data = (_openai if conn.mode == "openai" else _local)(conn, system, user, schema)
    return {"key": "", "model": conn.model, "data": data, "in": 0, "hit": 0, "out": 0, "usd": 0.0,
            "sec": time.time() - started}


def _openai(conn, system, user, schema):
    try:
        with openai.OpenAI(api_key=conn.key, base_url=OPENAI_URL, timeout=60, max_retries=2) as client:
            r = client.responses.parse(model=conn.model, text_format=schema,
                                       input=[{"role": "system", "content": system},
                                              {"role": "user", "content": user}])
    except openai.AuthenticationError:
        raise Problem("OpenAI가 이 API 키를 받지 않았습니다. 키를 다시 확인해 주세요.") from None
    except (openai.NotFoundError, openai.PermissionDeniedError):
        raise Problem(f"이 키로는 {conn.model} 모델을 쓸 수 없습니다. 모델 이름을 바꿔 주세요.") from None
    except openai.RateLimitError:
        raise Problem("이 API 키의 크레딧이나 사용 한도가 부족합니다.") from None
    except openai.BadRequestError:
        raise Problem(f"{conn.model} 모델이 이 요청을 처리하지 못했습니다. 다른 모델을 써 주세요.") from None
    except openai.APIError:
        raise Problem("OpenAI에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.") from None
    except ValidationError:
        raise Problem(f"{conn.model} 모델이 정해진 형식으로 답하지 못했습니다.") from None
    return r.output_parsed.model_dump() if r.output_parsed is not None else None


def _post(conn, payload):
    """응답 크기와 전체 시간을 제한해 읽는다. 다른 주소로 넘기는 응답은 따라가지 않는다."""
    headers = {"ngrok-skip-browser-warning": "1"}
    if conn.key:
        headers["Authorization"] = f"Bearer {conn.key}"
    end = time.monotonic() + DEADLINE
    try:
        with httpx.Client(timeout=httpx.Timeout(DEADLINE, connect=10), follow_redirects=False, trust_env=False) as c:
            with c.stream("POST", conn.base + "/chat/completions", json=payload, headers=headers) as r:
                body = b""
                for chunk in r.iter_bytes(65536):
                    body += chunk
                    if len(body) > MAX_RESPONSE or time.monotonic() > end:
                        raise Problem("로컬 LLM의 응답이 너무 크거나 오래 걸립니다.")
                return r.status_code, body
    except httpx.TimeoutException:
        raise Problem("로컬 LLM이 시간 안에 답하지 않았습니다. 더 작은 모델을 써 보세요.") from None
    except httpx.HTTPError:
        raise Problem("로컬 LLM 주소에 연결하지 못했습니다. 코랩이 켜져 있고 주소가 최신인지 확인해 주세요.") from None


def _local(conn, system, user, schema):
    spec = schema.model_json_schema()
    payload = {"model": conn.model, "temperature": 0, "stream": False, "max_tokens": 3000,
               "messages": [{"role": "system", "content": system + "\n\n아래 JSON 스키마에 맞는 JSON 하나만 출력한다.\n"
                             + json.dumps(spec, ensure_ascii=False)},
                            {"role": "user", "content": user}],
               "response_format": {"type": "json_schema",
                                   "json_schema": {"name": schema.__name__, "schema": spec}}}
    for attempt in range(2):
        status, body = _post(conn, payload)
        if status in (401, 403):
            raise Problem("로컬 LLM 서버가 접근을 거절했습니다. 키가 필요한 서버인지 확인해 주세요.")
        if status == 404:
            raise Problem(f"로컬 LLM 서버에서 {conn.model} 모델을 찾지 못했습니다. 모델 이름을 확인해 주세요.")
        if status != 200:
            raise Problem(f"로컬 LLM 서버가 오류를 돌려줬습니다(상태 {status}). 코랩이 켜져 있는지 확인해 주세요.")
        try:
            text = json.loads(body)["choices"][0]["message"]["content"]
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
            return schema.model_validate_json(text[text.index("{"):text.rindex("}") + 1]).model_dump()
        except (ValueError, KeyError, IndexError, TypeError):  # ValidationError도 ValueError다
            payload["temperature"] = 0.3
    raise Problem(f"{conn.model} 모델이 정해진 형식으로 답하지 못했습니다. 더 큰 모델을 써 보세요.")


class Ping(BaseModel):
    ok: bool


def check(conn):
    """저장하기 전에 한 번 불러 본다."""
    parse(conn, "연결 확인이다. ok에 true를 쓴다.", "연결 확인", Ping)
