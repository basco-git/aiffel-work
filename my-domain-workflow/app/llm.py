"""OpenAI 호환 /chat/completions 클라이언트(Gemini·vLLM 공용, httpx).

재시도 규칙(스킬 4절): 429(분당)·5xx·연결 오류는 2·4·8초 대기 후 최대 3회, 일일 한도·401·403은 재시도 없이 중단.
API 키는 이 모듈 밖으로 기록하지 않는다.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from . import config


class LLMError(Exception):
    """kind: 'transient'(재시도 소진) | 'fatal'(재시도 무의미)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list = field(default_factory=list)   # [{id, name, arguments(dict), bad_json(bool)}]
    message: dict = field(default_factory=dict)      # 대화에 그대로 붙일 assistant 메시지
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    cost_note: str = ""


def validate_base_url(url: str) -> str | None:
    """원격은 https만, localhost만 http 허용. 문제 있으면 한국어 사유."""
    p = urlparse(url or "")
    if p.scheme not in ("http", "https") or not p.hostname:
        return "주소 형식이 올바르지 않습니다."
    if p.scheme == "http" and p.hostname not in ("localhost", "127.0.0.1", "::1"):
        return "원격 주소는 https만 허용합니다."
    return None


def resolve_settings(settings: dict | None) -> dict:
    """요청 settings가 비면 .env 기본값을 쓴다."""
    s = dict(settings or {})
    provider = s.get("provider") or config.default_provider()
    d = config.provider_defaults("vllm" if provider == "vllm" else "gemini") if provider != "custom" else \
        {"base_url": "", "api_key": "", "model": "", "extra_headers": {}}
    out = {
        "provider": provider,
        "base_url": (s.get("base_url") or d["base_url"] or "").rstrip("/"),
        "api_key": s.get("api_key") or d["api_key"],
        "model": s.get("model") or d["model"],
        "extra_headers": dict(d["extra_headers"]),
        "tool_desc": s.get("tool_desc") or "long",
        "review": True if s.get("review") is None else bool(s.get("review")),
    }
    if "ngrok" in out["base_url"]:
        out["extra_headers"]["ngrok-skip-browser-warning"] = "1"
    return out


def strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"^.*?</think>", "", text, flags=re.S)  # 여는 태그 없이 닫힘만 있는 경우
    return text.replace("<think>", "").strip()


def _limit_kind(body: str) -> str:
    """429 본문 전체에서 한도 종류를 가른다(자르기 전 원문 기준)."""
    low = body.lower()
    if "perday" in low or "per day" in low:
        return "일일"
    if "perminute" in low or "per minute" in low:
        return "분당"
    return "알 수 없음"


def _classify(status: int, body: str) -> str:
    if status in (401, 403):
        return "fatal"
    if status == 429:
        return "fatal" if _limit_kind(body) == "일일" else "transient"
    if status >= 500 or status in (408, 409):
        return "transient"
    return "fatal"


_RETRY_DELAY = re.compile(r'"?retryDelay"?\s*[:=]\s*"?(\d+(?:\.\d+)?)\s*s', re.I)


def retry_delay(body: str) -> float | None:
    """429 응답 본문의 retryDelay(예: "12s")를 초로 읽는다. 없으면 None."""
    m = _RETRY_DELAY.search(body or "")
    return float(m.group(1)) if m else None


class LLMClient:
    def __init__(self, settings: dict, sleep=time.sleep):
        self.s = resolve_settings(settings)
        self.sleep = sleep

    def chat(self, messages: list, tools: list | None = None) -> LLMResponse:
        s = self.s
        if not s["base_url"] or not s["model"]:
            raise LLMError("fatal", "LLM 주소 또는 모델명이 설정되지 않았습니다(.env 또는 연결 설정 확인).")
        bad = validate_base_url(s["base_url"])
        if bad:
            raise LLMError("fatal", bad)
        body = {"model": s["model"], "messages": messages}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        headers = {"Content-Type": "application/json", **s["extra_headers"]}
        if s["api_key"]:
            headers["Authorization"] = "Bearer " + s["api_key"]
        url = s["base_url"] + "/chat/completions"

        last = ""
        delay = None
        for attempt in range(len(config.RETRY_WAITS) + 1):
            delay = None
            try:
                r = httpx.post(url, json=body, headers=headers, timeout=config.LLM_TIMEOUT)
            except httpx.HTTPError as e:
                last = f"연결 오류: {type(e).__name__}"
                kind = "transient"
            else:
                if r.status_code == 200:
                    return self._parse(r.json())
                kind = _classify(r.status_code, r.text)
                tag = f"[{_limit_kind(r.text)} 한도] " if r.status_code == 429 else ""  # 본문을 자르기 전에 판별
                last = f"{tag}LLM 서버 응답 {r.status_code}: {self._short(r.text, s['api_key'])}"
                if r.status_code == 429:
                    delay = retry_delay(r.text)
            if kind == "fatal":
                raise LLMError("fatal", last)
            if attempt < len(config.RETRY_WAITS):
                # 429 본문의 retryDelay가 0초처럼 짧게 오면 곧바로 3회를 소진한다(F4). 기본 대기보다 짧게는 기다리지 않는다.
                base = config.RETRY_WAITS[attempt]
                wait = min(max(delay, base), config.MAX_RETRY_DELAY) if delay is not None else base
                self.sleep(wait)
        raise LLMError("transient", last + " (재시도 3회 소진)")

    @staticmethod
    def _short(text: str, key: str) -> str:
        t = text[:300].replace("\n", " ")
        return t.replace(key, "***") if key else t

    def _parse(self, j: dict) -> LLMResponse:
        try:
            msg = j["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("transient", "LLM 응답 형식이 올바르지 않습니다.")
        usage = j.get("usage") or {}
        tin, tout = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            raw = fn.get("arguments") or "{}"
            bad = False
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (ValueError, TypeError):
                args, bad = {}, True
            calls.append({"id": tc.get("id") or f"call_{len(calls)}", "name": fn.get("name", ""),
                          "arguments": args, "bad_json": bad})
        content = strip_think(msg.get("content") or "")
        # 대화에 다시 붙일 메시지(추론 태그 제거, 제공자 추가 필드는 보존)
        keep = {k: v for k, v in msg.items() if k not in ("reasoning_content", "reasoning")}
        keep["content"] = content
        price = config.PRICES.get(self.s["model"])
        cost, note = (tin * price[0] / 1e6 + tout * price[1] / 1e6, "") if price else (0.0, "단가 미설정")
        return LLMResponse(content=content, tool_calls=calls, message=keep, tokens_in=tin, tokens_out=tout,
                           cost_usd=cost, cost_note=note)
