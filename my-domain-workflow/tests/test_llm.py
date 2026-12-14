from app import llm


def test_strip_think():
    assert llm.strip_think("<think>생각\n중</think>답입니다") == "답입니다"
    assert llm.strip_think("생각만 길게</think>답") == "답"


def test_base_url_rule():
    assert llm.validate_base_url("http://example.com/v1")
    assert llm.validate_base_url("http://localhost:8000/v1") is None
    assert llm.validate_base_url("https://x.ngrok-free.dev/v1") is None


def test_classify():
    assert llm._classify(401, "") == "fatal"
    assert llm._classify(429, "Quota exceeded RequestsPerDay") == "fatal"
    assert llm._classify(429, "quota per day limit") == "fatal"
    assert llm._classify(429, "rate limit per minute") == "transient"
    assert llm._classify(503, "") == "transient"


def test_retry_then_paused(monkeypatch):
    import httpx

    calls = []

    class R:
        status_code = 429
        text = "per minute"

    monkeypatch.setattr(httpx, "post", lambda *a, **k: calls.append(1) or R())
    waits = []
    c = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m", "api_key": "k"},
                      sleep=waits.append)
    e = None
    try:
        c.chat([{"role": "user", "content": "x"}])
    except llm.LLMError as err:
        e = err
    assert e is not None and e.kind == "transient"
    assert len(calls) == 4 and waits == [15, 30, 60]
    assert e.message.startswith("[분당 한도]")


def test_retry_delay_parsed():
    assert llm.retry_delay('{"error":{"details":[{"retryDelay":"12s"}]}}') == 12.0
    assert llm.retry_delay("no delay") is None


def test_retry_uses_retry_delay_and_label(monkeypatch):
    import httpx

    class R:
        status_code = 429
        text = '{"error":{"message":"Quota exceeded for metric ... GenerateRequestsPerMinute","details":[{"retryDelay":"12s"}]}}'

    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    waits = []
    c = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}, sleep=waits.append)
    try:
        c.chat([{"role": "user", "content": "x"}])
    except llm.LLMError as e:
        assert "[분당 한도]" in e.message
    assert waits == [15, 30, 60]  # retryDelay(12초)가 기본 대기보다 짧으면 기본 대기를 지킨다(F4)


def test_retry_delay_zero_still_waits(monkeypatch):
    import httpx

    class R:
        status_code = 429
        text = '{"error":{"message":"Quota exceeded ... GenerateRequestsPerMinute","details":[{"retryDelay":"0s"}]}}'

    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    waits = []
    c = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}, sleep=waits.append)
    try:
        c.chat([{"role": "user", "content": "x"}])
    except llm.LLMError:
        pass
    assert waits == [15, 30, 60]


def test_retry_delay_longer_than_base_is_followed(monkeypatch):
    import httpx

    class R:
        status_code = 429
        text = '{"error":{"message":"GenerateRequestsPerMinute","details":[{"retryDelay":"45s"}]}}'

    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    waits = []
    c = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}, sleep=waits.append)
    try:
        c.chat([{"role": "user", "content": "x"}])
    except llm.LLMError:
        pass
    assert waits == [45.0, 45.0, 60]


def test_daily_limit_label_before_truncation(monkeypatch):
    import httpx

    class R:
        status_code = 429
        text = "x" * 400 + " RequestsPerDay"  # 300자 뒤에 있어도 일일 한도로 판별

    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    waits = []
    c = llm.LLMClient({"provider": "custom", "base_url": "https://x.test/v1", "model": "m"}, sleep=waits.append)
    try:
        c.chat([{"role": "user", "content": "x"}])
    except llm.LLMError as e:
        assert e.kind == "fatal" and e.message.startswith("[일일 한도]")
    assert waits == []
