"""대회 제출: 이름을 UTF-8로 확실히 보낸다. 사용법: python submit.py <제출파일> (비밀번호는 환경변수 CONTEST_PIN)"""
import os, sys, json, uuid, urllib.request
URL = "https://routing-contest-140312194135.us-central1.run.app/api/submit"
TEAM = "\uc804\uc7ac\ubb38"  # 전재문 (셸 인코딩 영향을 피하려고 유니코드 이스케이프로 적음)
path = sys.argv[1]
b = uuid.uuid4().hex
def field(n, v): return f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode("utf-8")
body = field("team", TEAM) + field("pin", os.environ["CONTEST_PIN"])
body += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="submission.csv"\r\nContent-Type: text/csv\r\n\r\n'.encode()
body += open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
req = urllib.request.Request(URL, data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
print(json.dumps(json.load(urllib.request.urlopen(req)), ensure_ascii=False))
