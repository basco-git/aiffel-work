"""AI 연결 바꾸기 시험. 외부 호출과 비용 없이, PC에 띄운 가짜 LLM 서버로 확인한다.

python test_connection.py
"""
import json
import logging
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["LLM_ALLOW_LOCAL"] = "1"
import httpx
import uvicorn

import agent
import app
import connection as C
import llm
import router as R
from test_app import check, results, snapshot

KEY = "local-key-SECRET-9876"
seen = []
reply = {"mode": "ok"}


class FakeLLM(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        seen.append({"path": self.path, "auth": self.headers.get("authorization"), "body": body})
        mode = reply["mode"]
        if mode in ("404", "500", "302"):
            self.send_response(int(mode))
            if mode == "302":
                self.send_header("Location", "http://127.0.0.1:9/secret")
            self.send_header("content-length", "0")
            self.end_headers()
            return
        name = body["response_format"]["json_schema"]["name"]
        data = {"Ping": {"ok": True}, "RouteDecision": {"reason": "시험", "route": "OTHER", "confidence": 0.9}}.get(name, {})
        text = {"ok": json.dumps(data), "think": "<think>{생각}</think>```json\n" + json.dumps(data) + "\n```",
                "bad": "모르겠습니다", "big": "가" * 500_000}[mode]
        out = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        try:
            self.wfile.write(out)
        except OSError:
            pass

    def log_message(self, *args):
        pass


def problem(*args, **kw):
    try:
        C.make(*args, **kw)
    except C.Problem as e:
        return str(e)
    return ""


# ---------------------------------------------------------------- 주소 검사
C.ALLOW_LOCAL = False  # 공개 서버의 기본 상태
bad = ["http://abc.trycloudflare.com", "https://trycloudflare.com.evil.com", "https://eviltrycloudflare.com",
       "https://127.0.0.1", "http://localhost:11434", "https://169.254.169.254", "https://10.0.0.1/v1", "https://[::1]/",
       "https://a.trycloudflare.com@evil.com", "https://evil.com#.trycloudflare.com", "https://evil.com?.trycloudflare.com",
       "https://a.trycloudflare.com:8080", "https://a.trycloudflare.com/admin", "https://evil.com\\.trycloudflare.com",
       "https://a.trycloudflare.com:x", "file:///etc/passwd", "", "https://api.openai.com/v1"]
passed = [u for u in bad if not problem("local", url=u, model="m")]
check("공개 서버: 내부망·다른 주소 거절", not passed, f"{len(bad)}개 중 통과한 것 {passed}")
good = ["https://a-b.trycloudflare.com", "https://a-b.trycloudflare.com/v1/", " https://A-b.trycloudflare.com/v1/chat/completions"]
check("터널 주소는 /v1로 맞춤", {C.make("local", url=u, model="m").base for u in good} == {"https://a-b.trycloudflare.com/v1"})
check("키·모델 형식 검사", problem("openai", key="sk-a b\r\nX: y") and problem("openai") and problem("local", url=good[0])
      and problem("local", url=good[0], model="한글") and problem("other"))
check("키가 repr에 안 나옴", KEY not in repr(C.make("openai", key=KEY, default_model="m")))

# ---------------------------------------------------------------- 화면 API
C.ALLOW_LOCAL = True
logs = []
handler = logging.Handler()
handler.emit = lambda r: logs.append(r.getMessage())
logging.getLogger().addHandler(handler)
app.log.addHandler(handler)
fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
threading.Thread(target=fake.serve_forever, daemon=True).start()
LOCAL = f"http://127.0.0.1:{fake.server_port}"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app.app, host="127.0.0.1", port=port, log_level="warning", access_log=False))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
while not server.started:
    time.sleep(0.05)
before, cost = snapshot(), (llm.spent(), R.spent)
default_calls = []


def no_default(**kw):  # 기본 키로 나가는 호출은 이 시험에서 하나도 없어야 한다
    default_calls.append(kw["model"])
    raise RuntimeError("기본 연결 호출")


R.client.responses.parse = no_default
real_ask = agent.ask


def ask(question, history=None, classifier=None):
    """두 경로(분류, 그 밖의 호출)를 실제 함수로 한 번씩 부른다."""
    a = R.llm_classify(llm.CLS_SPACE, "분류", question)
    b = llm.parse("gate", agent.MODEL, "확인", question, C.Ping)
    return {"답": f"{a['pred']} {b['data']['ok']}", "범주": "OTHER", "확신도": 0.9, "갈래": "즉시 답변", "조항 번호": [],
            "이유": "", "바꾼 문의": question, "코드 검사": ""}


agent.ask = ask
new = lambda: httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30)
a, b = new(), new()
connect = lambda c, **kw: c.post("/api/connection", json=kw)
question = lambda c: c.post("/api/ask", json={"question": "개인 문의 원문"})
state = lambda c: c.get("/api/state").json()

check("처음은 기본 연결", state(a)["connection"]["mode"] == "default")
r = connect(a, mode="local", url=LOCAL, model="gemma3:12b", key=KEY)
check("로컬 LLM 연결", r.status_code == 200 and r.json()["mode"] == "local" and r.json()["key_tail"] == "9876", r.text)
check("주소·키·모델이 그대로 전달", seen[-1]["path"] == "/v1/chat/completions" and seen[-1]["auth"] == f"Bearer {KEY}"
      and seen[-1]["body"]["model"] == "gemma3:12b")
left = state(a)["remaining"]
r = question(a)
check("문의가 바꾼 연결로 감", r.status_code == 200 and r.json()["conversation"]["turns"][0]["answer"] == "OTHER True"
      and not default_calls)
check("시연 횟수를 쓰지 않음", state(a)["remaining"] == left)
check("다른 방문자는 기본 연결 그대로", state(b)["connection"]["mode"] == "default" and question(b).status_code == 503
      and default_calls, str(default_calls))
default_calls.clear()

used = []
agent.rewrite, agent.split = (lambda s: {"query": s["question"]}), (lambda s: ["가", "나", "다"])
agent.run_one = lambda q, *args: used.append(C.current.get())
agent.merge = lambda q, parts, qs: None
token = C.current.set("바꾼 연결")
real_ask("용건 셋")
C.current.reset(token)
check("용건을 나눠 동시에 처리해도 바꾼 연결 유지", used == ["바꾼 연결"] * 3, str(used))

reply["mode"] = "think"
check("생각 글·코드 블록이 섞여도 읽음", question(a).status_code == 200)
expect = {"bad": "정해진 형식", "404": "모델을 찾지", "500": "오류를 돌려", "302": "상태 302", "big": "너무 크거나"}
got = {}
for mode in expect:
    reply["mode"] = mode
    r = question(a)
    got[mode] = r.status_code == 502 and expect[mode] in r.json()["detail"]
check("로컬 LLM 오류마다 안내", all(got.values()), str(got))
r = connect(a, mode="local", url=LOCAL, model="other")
check("확인에 실패하면 기존 연결 유지", r.status_code == 400 and state(a)["connection"]["model"] == "gemma3:12b")
reply["mode"] = "ok"
n = len(seen)
check("서버의 기본 키는 로컬 LLM에 안 감", connect(a, mode="local", url=LOCAL, model="m").status_code == 200
      and len(seen) == n + 1 and seen[-1]["auth"] is None)
check("기본 연결로 되돌리기", connect(a, mode="default").json()["mode"] == "default" and question(a).status_code == 503 and default_calls)
codes = [connect(b, mode="local", url=LOCAL, model="m").status_code for _ in range(app.CHECK_LIMIT + 1)]
check("연결 확인 횟수 제한", codes == [200] * app.CHECK_LIMIT + [429], str(codes))
R.HAS_KEY = False
r = question(new())
check("서버 키가 없으면 AI 연결 안내", r.status_code == 503 and "AI 연결" in r.json()["detail"])
check("키가 없어도 바꾼 연결은 됨", question(b).status_code == 200)
check("비용 기록·디스크 변화 없음", snapshot() == before and (llm.spent(), R.spent) == cost)
check("로그에 키·문의 원문 없음", not any(KEY in m or "개인 문의" in m for m in logs), f"{len(logs)}줄")
check("응답에 키 전체 없음", KEY not in json.dumps(state(b)) + r.text)
server.should_exit = True
thread.join(timeout=10)
print(f"결과: {sum(results)}/{len(results)} 통과")
sys.exit(0 if all(results) else 1)
