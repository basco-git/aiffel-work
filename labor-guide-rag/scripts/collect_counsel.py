"""Collect only the official answer, excluding the citizen's question."""

import hashlib
from datetime import datetime

from bs4 import BeautifulSoup

from collect_sources import KST, ROOT, get, save_json

URL = "https://www.moel.go.kr/minwon/fastcounsel/fastcounselView.do?inetDcssMngId=202601191009283160707"


def main():
    content, _ = get(URL)
    soup = BeautifulSoup(content, "html.parser")
    label = next(t for t in soup.find_all("dt") if t.get_text(strip=True) == "답변")
    answer = label.find_next_sibling("dd").get_text("\n", strip=True)
    if "회계연도" not in answer or "별도의 법적인 효력" not in answer:
        raise ValueError("Official answer selector or disclaimer changed")
    save_json(ROOT / "data/sources/moel-fiscal-leave.json", {
        "id": "moel-fiscal-leave", "title": "입사일·회계연도 기준 연차 부여 및 퇴직 정산에 관한 빠른인터넷상담",
        "url": URL, "institution": "고용노동부", "source_type": "공식 인터넷상담",
        "retrieved_at": datetime.now(KST).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(content).hexdigest(), "answer": answer,
        "published_date": None, "status": "source_checked_pending_domain_review",
        "limitations": ["상담 답변은 별도 법적 효력을 부여하는 결정·판단이 아님",
                        "화면에서 게시일 확인 못함: URL 식별자를 게시일로 추정하지 않음",
                        "인용된 과거 회시 원문과 이후 변경 여부는 추가 검증 필요"],
    })
    print("moel-fiscal-leave: official answer extracted; citizen question excluded")


if __name__ == "__main__":
    main()
