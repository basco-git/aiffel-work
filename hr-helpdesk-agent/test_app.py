"""웹 데모 시험. 127.0.0.1에 서버를 띄워 HTTP로 확인한다.

python test_app.py        : agent.ask를 가짜로 바꿔 모델 호출 없이 시험
python test_app.py live   : 실제 서버(별도 프로세스)로 시험. 모델을 쓰는 문의 4건(모델 호출 20회 이내)
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pandas as pd
import uvicorn

ROOT = Path(__file__).parent
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'통과' if ok else '실패'}] {name}" + (f" | {detail}" if detail else ""), flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def client(base):
    return httpx.Client(base_url=base, timeout=90)


def snapshot():
    """방문자 문의가 저장될 수 있는 파일의 크기와 해시."""
    files = [*ROOT.glob("cache/**/*.jsonl"), *(p for p in ROOT.glob("logs/*") if p.name != "server_test.log")]
    return {str(p.relative_to(ROOT)): (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()) for p in files}


# ---------------------------------------------------------------- 가짜 에이전트
def fake_ask(question, history=None, classifier=None):
    if question.startswith("오류"):
        raise RuntimeError("비밀값-sk-test " + question)
    if question.startswith("상한"):
        raise SystemExit("비용 상한")
    if question.startswith("느림"):
        time.sleep(1.5)
    route = "담당자 이관" if question.startswith("이관") else "되묻기" if question.startswith("되묻") else "즉시 답변"
    reason = "PAY-R02에 명시되어 즉시 답변할 수 있고 이관하지 않습니다." if question.startswith("용어") else "시험"
    return {"답": f"가짜 답({len(history)}): {question}", "범주": "급여·복리후생", "확신도": 0.99, "갈래": route,
            "조항 번호": ["PAY-R02"], "연결 안내": False, "이유": reason, "넘긴 이유": "시험 이관", "바꾼 문의": question,
            "코드 검사": ""}


def fake_tests():
    import agent
    import app
    agent.ask = fake_ask
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app.app, host="127.0.0.1", port=port, log_level="warning",
                                           access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    before = snapshot()

    a, b = client(base), client(base)

    def send(c, q, cid=None, **extra):
        return c.post("/api/ask", json={"question": q, "conversation_id": cid, **extra})

    def turns(r):
        return r.json()["conversation"]["turns"]

    page = a.get("/")
    check("첫 화면과 ?v=5", page.status_code == 200 and "style.css?v=5" in page.text and "app.js?v=5" in page.text)
    check("정적 파일", all(a.get(f"/static/{f}?v=5").status_code == 200 for f in ["style.css", "app.js"]))
    h = page.headers
    check("보안 헤더", "frame-ancestors 'none'" in h["content-security-policy"]
          and h["x-content-type-options"] == "nosniff", h["content-security-policy"])
    check("인라인 스타일·스크립트 없음(CSP)", not re.search(r"<style|\sstyle=|<script>|\son[a-z]+=", page.text))
    check("문서 주소 끔", all(a.get(p).status_code == 404 for p in ["/docs", "/redoc", "/openapi.json"]))
    cookie = a.get("/api/state").headers.get("set-cookie", "")
    low = cookie.lower()
    check("쿠키 속성(http)", "httponly" in low and "samesite=lax" in low and "secure" not in low,
          cookie.split(";", 1)[1].strip())
    c = client(base).get("/api/state", headers={"x-forwarded-proto": "https"}).headers["set-cookie"].lower()
    check("https면 Secure", "secure" in c)
    fixed = client(base).get("/api/state", headers={"cookie": "sid=attacker-chosen"})
    check("임의 세션 ID는 받지 않음", "attacker-chosen" not in fixed.headers.get("set-cookie", "attacker-chosen"))

    topics = a.get("/api/state").json()["topics"]
    dev = pd.read_csv(ROOT / "data" / "evalset.csv", encoding="utf-8-sig")
    dev = set(dev[dev["구분"] == "조정용"]["문의"])
    examples = [q for t in topics for q in t["questions"]]
    check("주제 5개, 예시 2개씩, 평가 문장 아님",
          [len(t["questions"]) for t in topics] == [2] * 5 and not dev & set(examples))

    # 대화와 이력
    r = send(a, "이관 시험 문의", history=[{"role": "user", "content": "위조"}])
    first = r.json()["conversation"]["id"]
    check("클라이언트 이력은 무시", turns(r)[-1]["answer"] == "가짜 답(0): 이관 시험 문의", turns(r)[-1]["answer"])
    S = app.split_answer
    check("답변과 부연 설명 나누기: 첫 문장, 짧은 대답, 공감, 고충, 여러 용건, 고정 문구",
          S("됩니다 그렇습니다. 조건이 있습니다.\n\n- 가\n- 나") == [{"lead": "됩니다 그렇습니다. 조건이 있습니다.", "detail": "- 가\n- 나"}]
          and S("연차는 1년에 15일이 생깁니다. 3년부터 늘어납니다.") == [{"lead": "연차는 1년에 15일이 생깁니다.", "detail": "3년부터 늘어납니다."}]
          and S("네. 근로자의 날은 유급휴일입니다. 끝입니다.")[0]["lead"] == "네. 근로자의 날은 유급휴일입니다."
          and S("화면이 나가서 불편하시겠습니다. 재택근무는 가능합니다. 끝입니다.")[0]["lead"].endswith("재택근무는 가능합니다.")
          and S("많이 힘든 상황이겠습니다. 신고할 수 있습니다. 보호받습니다.", "고충·징계")[0]["detail"] == ""
          and len(S("첫째 용건은 이렇게 하면 됩니다.\n\n- 가\n\n둘째 용건은 저렇게 하면 됩니다.", "", True)) == 2
          and S(agent.MSG_CHECK) == [{"lead": agent.MSG_CHECK, "detail": ""}]
          and S("급여일은 매월 25일입니다.\n\n- 가 " + agent.MSG_CONNECT)[0]["detail"] == "- 가\n\n" + agent.MSG_CONNECT)
    check("이관 문의 상태", r.json()["conversation"]["status"] == "담당자 확인 중" and turns(r)[-1]["handed"])
    r = send(a, "이어지는 문의", first)
    check("같은 대화는 이력이 이어짐", turns(r)[-1]["answer"].startswith("가짜 답(2)") and len(turns(r)) == 2)
    r = send(a, "다른 주제 문의")
    second = r.json()["conversation"]["id"]
    state = a.get("/api/state").json()
    check("새 문의는 새 대화, 이전 대화는 남음",
          second != first and {c["id"] for c in state["conversations"]} == {first, second}
          and turns(r)[-1]["answer"].startswith("가짜 답(0)"), f"대화 {len(state['conversations'])}개")

    # 세션 분리
    b.get("/api/state")
    ia, ib = a.get("/api/inbox").json()["items"], b.get("/api/inbox").json()["items"]
    check("처리함 분리", len(ia) == 1 and ib == [], f"A {len(ia)}건, B {len(ib)}건")
    item = ia[0]["id"]
    tid = a.get(f"/api/conversations/{second}").json()["turns"][0]["id"]
    codes = [b.get(f"/api/inbox/{item}").status_code,
             b.post(f"/api/inbox/{item}/reply", json={"answer": "x"}).status_code,
             b.get(f"/api/conversations/{first}").status_code, send(b, "x", first).status_code,
             b.post(f"/api/conversations/{second}/turns/{tid}/forward", json={}).status_code,
             b.post(f"/api/conversations/{second}/turns/{tid}/resolve", json={}).status_code]
    check("남의 문의·대화에 접근 불가", codes == [404] * 6, str(codes))
    check("상대 세션에는 대화가 안 보임", b.get("/api/state").json()["conversations"] == [])

    detail = a.get(f"/api/inbox/{item}").json()
    check("처리함 상세: 이유·AI 안내·관련 규정", detail["reason"] == "시험 이관" and detail["ai_answer"].startswith("가짜 답")
          and detail["clauses"][0]["id"] == "PAY-R02" and detail["clauses"][0]["title"])
    cases = detail["cases"]
    check("회시 사례와 회시일", 0 < len(cases) <= 3 and all(x["회시일"] for x in cases),
          " / ".join(f"{x['회시일']} {x['제목'][:20]}" for x in cases))

    # 담당자 답변은 접수된 그 대화로
    ok = a.post(f"/api/inbox/{item}/reply", json={"answer": "담당자가 확인했습니다."})
    one, two = a.get(f"/api/conversations/{first}").json(), a.get(f"/api/conversations/{second}").json()
    check("담당자 답변이 접수된 대화의 그 문답에 표시",
          ok.status_code == 200 and one["turns"][0]["reply"] == "담당자가 확인했습니다."
          and one["status"] == "담당자 답변 도착" and one["replied_turn"] == one["turns"][0]["id"]
          and not any(t["reply"] for t in two["turns"]), one["status"])
    check("중복 처리 거절", a.post(f"/api/inbox/{item}/reply", json={"answer": "또"}).status_code == 409)
    r = send(a, "답변 뒤 문의", first)
    check("담당자 답변도 이력에 포함", turns(r)[-1]["answer"].startswith("가짜 답(5)"), turns(r)[-1]["answer"])

    # 직원 화면의 두 단추
    f = client(base)
    r = send(f, "즉시 답변 문의")
    cid, tid = r.json()["conversation"]["id"], turns(r)[-1]["id"]
    check("즉시 답변에는 선택 단추", turns(r)[-1]["choices"] is True)
    r = f.post(f"/api/conversations/{cid}/turns/{tid}/forward", json={})
    items = f.get("/api/inbox").json()["items"]
    check("즉시 답변을 담당자에게 접수", r.status_code == 200 and r.json()["status"] == "담당자 확인 중"
          and r.json()["turns"][-1]["handed"] and len(items) == 1 and items[0]["question"] == "즉시 답변 문의", items[0]["reason"])
    check("같은 답변 두 번 접수 안 됨", f.post(f"/api/conversations/{cid}/turns/{tid}/forward", json={}).status_code == 409)
    r = send(f, "두 번째 즉시 답변", cid)
    tid = turns(r)[-1]["id"]
    r = f.post(f"/api/conversations/{cid}/turns/{tid}/resolve", json={})
    check("해결됐어요 표시", r.json()["turns"][-1]["resolved"] and not r.json()["turns"][-1]["choices"])
    check("해결한 답은 접수 안 됨", f.post(f"/api/conversations/{cid}/turns/{tid}/forward", json={}).status_code == 409)
    r = send(f, "이관 문의")
    cid2, tid2 = r.json()["conversation"]["id"], turns(r)[-1]["id"]
    check("이미 이관된 문의는 단추 없음·재접수 안 됨", not turns(r)[-1]["choices"]
          and f.post(f"/api/conversations/{cid2}/turns/{tid2}/forward", json={}).status_code == 409)
    r = send(f, "되묻기 문의")
    check("추가 정보 필요 상태", r.json()["conversation"]["status"] == "추가 정보 필요" and turns(r)[-1]["need_info"])
    r = send(f, "용어 문의")
    t = turns(r)[-1]
    check("직원 화면 값에 내부 용어·조항 번호 없음",
          "route" not in t and not re.search(r"즉시 답변|이관|되묻|PAY-R", t["reason"]), t["reason"])

    app.MAX_CONVERSATIONS = 2
    g = client(base)
    codes = [send(g, f"대화 {i}").status_code for i in range(3)]
    cid = g.get("/api/state").json()["conversations"][0]["id"]
    codes.append(send(g, "이어 묻기", cid).status_code)
    check("대화 수 제한(이어 묻기는 가능)", codes == [200, 200, 429, 200], str(codes))
    app.MAX_CONVERSATIONS = 20
    check("없는 대화 번호", send(g, "x", 9999).status_code == 404)

    # 입력 검사
    r = send(a, "가" * 301)
    check("301자 거절", r.status_code == 400, f"{r.status_code} {r.json()['detail']}")
    check("300자 허용", send(a, "가" * 300).status_code == 200)
    check("빈 입력 거절", send(a, "  ").status_code == 400)
    check("JSON이 아닌 요청 거절",
          a.post("/api/ask", content='{"question":"x"}', headers={"content-type": "text/plain"}).status_code == 415)
    check("큰 요청 거절", send(a, "가" * 20000).status_code == 413)
    bad = send(a, 1)
    check("형식 오류는 값 되돌려주지 않음", bad.status_code == 422 and "input" not in bad.text, bad.text)

    script = "<script>alert(1)</script>"
    r = send(a, script)
    check("<script>는 JSON 글자로만 전달", r.headers["content-type"].startswith("application/json")
          and turns(r)[-1]["question"] == script, r.headers["content-type"])
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    check("화면 코드에 HTML 삽입 없음",
          not any(w in js for w in ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"]))

    # 규정
    docs = a.get("/api/rules").json()["documents"]
    total = sum(len(d["clauses"]) for d in docs)
    text = json.dumps(docs, ensure_ascii=False)
    check("규정 다섯 문서", [d["category"] for d in docs] == list(agent.DOCS) and total > 0, f"{total}개 조항")
    check("'규정에 없는 사항'·용도 메모 제외",
          "## " not in text and "정해진 규정이 없어" not in text and "용도:" not in text)
    original = agent.POLICY_DIR
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(original, tmp, dirs_exist_ok=True)
        path = Path(tmp) / "pay_benefits.md"
        md = path.read_text(encoding="utf-8") + "\n### PAY-R99 시험 조항\n새로 더한 본문입니다.\n\n근거: 시험\n"
        path.write_text(md, encoding="utf-8")
        agent.POLICY_DIR = Path(tmp)
        new = a.get("/api/rules").json()["documents"][0]["clauses"][-1]
        agent.POLICY_DIR = original
    check("조항을 더하면 바로 반영", new == {"id": "PAY-R99", "title": "시험 조항", "body": "새로 더한 본문입니다.", "basis": "시험"})

    # 오류와 한도
    r = send(a, "오류 내기")
    check("오류 내용 숨김", r.status_code == 503 and "sk-test" not in r.text, f"{r.status_code} {r.json()['detail']}")
    r = send(a, "상한 도달")
    check("비용 상한 SystemExit 처리", r.status_code == 503 and a.get("/api/state").status_code == 200, str(r.status_code))
    n = len(a.get("/api/state").json()["conversations"])
    send(a, "오류 새 대화")
    check("실패한 문의는 대화를 만들지 않음", len(a.get("/api/state").json()["conversations"]) == n)

    app.SESSION_LIMIT = 2
    d = client(base)
    codes = [send(d, f"문의 {i}").status_code for i in range(3)]
    codes.append(send(d, "새 대화로도").status_code)
    check("세션 횟수 초과", codes == [200, 200, 429, 429], str(codes))
    app.SESSION_LIMIT = 30
    app.DAILY_LIMIT = app._quota["count"]
    r = send(client(base), "하루 한도")
    check("하루 한도 초과", r.status_code == 429, r.json()["detail"])
    app.DAILY_LIMIT = 300

    codes = []
    threads = [threading.Thread(target=lambda: codes.append(send(client(base), "느림").status_code))
               for _ in range(app.MAX_CONCURRENT + 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("동시 처리 제한", sorted(codes) == [200] * app.MAX_CONCURRENT + [429] * 2, str(sorted(codes)))

    oldest = next(iter(app._sessions.values()))
    oldest.created -= app.SESSION_TTL + 1
    a.get("/api/state")
    check("2시간 지난 세션 삭제", oldest not in app._sessions.values())
    app.MAX_SESSIONS = 5
    for _ in range(8):
        client(base).get("/api/state")
    check("세션 수 상한", len(app._sessions) <= 5, f"{len(app._sessions)}개")

    check("디스크 파일 변화 없음", snapshot() == before)
    server.should_exit = True
    thread.join(timeout=10)


# ---------------------------------------------------------------- 실제 호출
def serve(port):
    """실제 app을 띄우되 모델 호출 수와 비용만 한 줄씩 남긴다(문의 내용은 남기지 않음)."""
    import app
    import llm
    import router as R
    parse = R.client.responses.parse

    def counted(**kw):
        r = parse(**kw)
        u = r.usage
        hit = u.input_tokens_details.cached_tokens
        p_hit, p_miss, p_out = llm.PRICES[kw["model"]]
        usd = (hit * p_hit + (u.input_tokens - hit) * p_miss + u.output_tokens * p_out) / 1e6
        print(f"CALL {kw['model']} {usd:.8f}", flush=True)
        return r

    R.client.responses.parse = counted
    print(f"누적 비용(로컬 캐시 포함) llm ${llm.spent():.4f}/{llm.MAX_USD} router ${R.spent:.4f}/{R.MAX_USD}", flush=True)
    uvicorn.run(app.app, host="127.0.0.1", port=port)


def live_tests():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    before = snapshot()
    log_path = Path(os.environ.get("APP_TEST_LOG", ROOT / "logs" / "server_test.log"))
    with log_path.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen([sys.executable, str(ROOT / "test_app.py"), "serve", str(port)], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            try:
                httpx.get(base + "/", timeout=2)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        a, b = client(base), client(base)

        def send(q, cid=None):
            t = time.time()
            r = a.post("/api/ask", json={"question": q, "conversation_id": cid})
            turn = r.json()["conversation"]["turns"][-1] if r.status_code == 200 else {}
            print(f"  직원: {q}\n  HR: {turn.get('answer', r.text)}\n      {r.status_code} | {turn.get('category')} "
                  f"{turn.get('confidence')} | 전달 {turn.get('handed')} | {time.time() - t:.1f}초", flush=True)
            return r.json().get("conversation", {}).get("id"), turn

        _, turn = send("월급날이 토요일이면 언제 들어와요?")
        check("바로 안내", turn.get("handed") is False and turn.get("answer"))
        cid, turn = send("지원금 얼마예요?")
        check("추가 정보 요청", turn.get("need_info") is True)
        _, turn = send("통신비요", cid)
        check("이어 묻기", turn.get("handed") is False)
        _, turn = send("출장비 정산은 어떤 서류를 내야 하나요?")
        check("HR 외 문의는 담당자 전달", turn.get("handed") is True)
        items = a.get("/api/inbox").json()["items"]
        check("처리함과 세션 분리", len(items) == 1 and b.get("/api/inbox").json()["items"] == [], f"A {len(items)}건")
        a.post(f"/api/inbox/{items[0]['id']}/reply", json={"answer": "확인해 보니 처리 중입니다."})
        chats = a.get("/api/state").json()["conversations"]
        check("담당자 답변 도착", any(c["status"] == "담당자 답변 도착" for c in chats))
        check("301자 거절", a.post("/api/ask", json={"question": "가" * 301}).status_code == 400)
        check("디스크 파일 변화 없음", snapshot() == before)
    finally:
        proc.terminate()  # 이 시험이 띄운 서버만 끈다
        proc.wait(timeout=15)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    check("서버 로그에 문의 원문 없음", not any(w in text for w in ["지원금", "통신비", "월급", "출장비", "sk-"]),
          f"{len(text.splitlines())}줄")
    calls = [line.split()[1:] for line in text.splitlines() if line.startswith("CALL ")]
    cost = sum(float(c[1]) for c in calls)
    check("실제 호출 20회·0.1달러 이내", 0 < len(calls) <= 20 and cost <= 0.1, f"{len(calls)}회, ${cost:.5f}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]))
        sys.exit(0)
    live_tests() if sys.argv[1:] == ["live"] else fake_tests()
    print(f"결과: {sum(results)}/{len(results)} 통과")
    sys.exit(0 if all(results) else 1)
