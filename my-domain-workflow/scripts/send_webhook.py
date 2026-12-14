"""가상 인사 시스템: 퇴사 등록 이벤트를 웹훅으로 보낸다.

사용: WEBHOOK_SECRET=... python scripts/send_webhook.py [서버주소] [사번] [퇴사일] [사유범주] [입력코드]
예:   WEBHOOK_SECRET=local-test-secret python scripts/send_webhook.py http://localhost:8765 E003 2026-12-31 restructuring 11
비밀값은 환경변수로만 받는다(명령줄·파일에 남기지 않음).
"""
import json
import os
import sys
import time
import urllib.request

url, emp, day, cat, code = (sys.argv[1:] + ["http://localhost:8765", "E006", "2026-12-31", "personal_voluntary", "11"][len(sys.argv) - 1:])[:5]
secret = os.environ.get("WEBHOOK_SECRET", "")
if not secret:
    sys.exit("WEBHOOK_SECRET 환경변수가 필요합니다.")
ev = {"event_id": f"hr-{emp}-{int(time.time())}", "event_type": "employee.resignation_registered",
      "employee_id": emp, "resign_date": day, "reason_category": cat, "program_loss_code": code}
req = urllib.request.Request(url.rstrip("/") + "/api/webhook/offboarding", data=json.dumps(ev).encode(),
                             headers={"Content-Type": "application/json", "X-Webhook-Secret": secret}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        print(r.status, json.dumps(json.load(r), ensure_ascii=False))
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode("utf-8", "replace"))
    sys.exit(1)
