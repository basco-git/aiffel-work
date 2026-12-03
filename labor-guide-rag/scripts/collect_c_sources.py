"""Archive the official 2026 MOEL employer-subsidy booklet.

This is a dated government guide, not a live budget/eligibility lookup. Selected
pages are reviewed separately before being added to the RAG corpus.
Run: uv run --no-project --with pypdf==7.2.0 python scripts/collect_c_sources.py
"""
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
URL = "https://www.moel.go.kr/common/downloadFile.do?bbs_id=9&bbs_seq=20260300763&file_ext=pdf&file_seq=20260301413"


def main():
    request = Request(URL, headers={"User-Agent": "LaborGuideRAG-Education/0.1"})
    with urlopen(request, timeout=90) as response:
        content = response.read()
    if not content.startswith(b"%PDF-"):
        raise ValueError("Official booklet endpoint did not return a PDF")
    reader = PdfReader(io.BytesIO(content))
    pages = [{"pdf_page": i + 1, "text": p.extract_text() or ""} for i, p in enumerate(reader.pages)]
    if not any("2026" in p["text"] for p in pages[:3]):
        raise ValueError("Unexpected booklet year; recheck before publishing")
    source = {
        "id": "moel-subsidies-2026", "title": "2026년 고용장려금 지원제도",
        "institution": "고용노동부", "source_type": "공식 제도안내", "policy_year": 2026,
        "url": URL, "retrieved_at": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(content).hexdigest(), "page_count": len(pages), "pages": pages,
        "limitations": ["2026년 안내책자이며 수집일 현재의 최신 변경·잔여예산·접수 가능 여부를 실시간 확인한 것은 아님",
                         "법령 원문이 아닌 공식 제도안내. 금액은 상한·지원 조건·중복 제한과 함께 읽어야 함",
                         "PDF 표의 읽기 순서를 화면과 대조해야 함"],
    }
    raw = ROOT / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "moel-subsidies-2026.pdf").write_bytes(content)
    (ROOT / "data/sources/moel-subsidies-2026.json").write_text(
        json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Archived {len(pages)} pages, sha256={source['sha256']}")
    for p in pages:
        print(p["pdf_page"], len(p["text"]), p["text"].replace("\n", " ")[:110])


if __name__ == "__main__":
    main()
