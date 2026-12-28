"""LLM 호출: 같은 입력은 저장된 답을 쓰고, 쓴 금액을 기록하고, 상한에 닿으면 멈춘다."""
import hashlib
import json
import os
import threading
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
MODEL = os.getenv("OPENAI_MODEL", "gpt-6-luna")
MAX_USD = float(os.getenv("LLM_MAX_USD", "0.3"))
PRICE_IN, PRICE_OUT = 0.125, 0.50          # 100만 토큰당 달러(hr-helpdesk-agent에서 쓴 단가)
LOG = ROOT / "data/llm_cache.jsonl"
_lock = threading.Lock()
_cache = {}
if LOG.exists():
    for line in LOG.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        _cache[r["key"]] = r


def spent():
    return sum(r["usd"] for r in _cache.values())


def parse(task, system, user, schema, effort=None):
    """schema(pydantic)에 맞춘 답을 dict로 돌려준다."""
    key = hashlib.sha1(json.dumps([MODEL, system, user, schema.model_json_schema()] + ([effort] if effort else []), ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if key in _cache:
        return _cache[key]["data"]
    if spent() >= MAX_USD:
        raise RuntimeError(f"비용 상한 ${MAX_USD}에 닿아 멈춤")
    from openai import OpenAI
    r = OpenAI(timeout=60, max_retries=2).responses.parse(
        model=MODEL, text_format=schema, **({"reasoning": {"effort": effort}} if effort else {}), input=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    if r.output_parsed is None:
        raise RuntimeError("모델이 형식에 맞는 답을 주지 않음")
    u = r.usage
    rec = dict(key=key, task=task, model=r.model, tokens_in=u.input_tokens, tokens_out=u.output_tokens,
               usd=(u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT) / 1e6, data=r.output_parsed.model_dump())
    with _lock:
        _cache[key] = rec
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec["data"]


def respond(task, system, items, tools, effort="low"):
    """도구를 고를 수 있는 호출. {text, calls:[{call_id, name, arguments}]}를 돌려준다. 캐시·상한은 parse와 같다."""
    key = hashlib.sha1(json.dumps([MODEL, system, items, tools, effort], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if key in _cache:
        return _cache[key]["data"]
    if spent() >= MAX_USD:
        raise RuntimeError(f"비용 상한 ${MAX_USD}에 닿아 멈춤")
    from openai import OpenAI
    r = OpenAI(timeout=60, max_retries=2).responses.create(
        model=MODEL, instructions=system, input=items, tools=tools, reasoning={"effort": effort}, max_output_tokens=3000)
    u = r.usage
    data = dict(text=r.output_text, calls=[dict(call_id=o.call_id, name=o.name, arguments=o.arguments) for o in r.output if o.type == "function_call"])
    rec = dict(key=key, task=task, model=r.model, tokens_in=u.input_tokens, tokens_out=u.output_tokens,
               usd=(u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT) / 1e6, data=data)
    with _lock:
        _cache[key] = rec
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return data
