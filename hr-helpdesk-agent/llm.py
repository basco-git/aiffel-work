"""에이전트·채점기의 LLM 호출: 캐시, 비용 기록, 비용 상한.

캐시는 cache/agent/ 와 cache/agent_cls.jsonl(실시간 분류)에 둔다. 라우터 실험의 비용과는 따로 센다.
"""
import hashlib
import json
import os
import threading
import time

import connection
import router as R

AGENT_DIR = R.CACHE_DIR / "agent"
AGENT_DIR.mkdir(parents=True, exist_ok=True)
CLS_SPACE = "agent_cls"
MAX_USD = float(os.getenv("LLM_MAX_USD", "7"))  # 실험 상한 7달러(2026-12-23 사용자 승인). 배포에서는 더 낮게 둔다
# 100만 토큰당 달러: 캐시 입력, 캐시되지 않은 입력(캐시 쓰기 단가), 출력
PRICES = {"gpt-6-luna": (0.01, 0.125, 0.50), "gpt-6.1-terra": (0.05, 1.25, 5.00)}

_lock = threading.Lock()
_cache = {}
for _p in AGENT_DIR.glob("*.jsonl"):
    for _line in _p.read_text(encoding="utf-8").splitlines():
        if _line.strip():
            _r = json.loads(_line)
            _cache[_r["key"]] = _r


def spent():
    with _lock:
        total = sum(r["usd"] for r in _cache.values())
    return total + sum(r["usd"] for r in list(R._caches.get(CLS_SPACE, {}).values()))


def parse(space, model, system, user, schema):
    if conn := connection.current.get():  # 방문자가 바꾼 연결: 캐시·비용 기록을 거치지 않는다
        return connection.parse(conn, system, user, schema)
    request = {"model": model, "system": system, "user": user, "schema": schema.model_json_schema()}
    key = hashlib.sha1(json.dumps(request, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if key in _cache:
        return _cache[key]
    if spent() >= MAX_USD:
        raise SystemExit(f"비용 상한 ${MAX_USD}에 닿아 멈춤")
    started = time.time()
    r = R.client.responses.parse(model=model, text_format=schema,
                                 input=[{"role": "system", "content": system},
                                        {"role": "user", "content": user}])
    d, u = r.output_parsed, r.usage
    hit = u.input_tokens_details.cached_tokens
    p_hit, p_miss, p_out = PRICES[model]
    rec = {"key": key, "model": r.model, "data": d.model_dump() if d is not None else None,
           "in": u.input_tokens, "hit": hit, "out": u.output_tokens,
           "usd": (hit * p_hit + (u.input_tokens - hit) * p_miss + u.output_tokens * p_out) / 1e6,
           "sec": time.time() - started}
    with _lock:
        _cache[key] = rec
        with (AGENT_DIR / f"{space}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec
