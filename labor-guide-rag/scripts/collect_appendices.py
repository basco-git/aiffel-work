"""Download two key LSA decree appendices via links in the official viewer."""

import hashlib
import io
import re
from datetime import datetime

from bs4 import BeautifulSoup
from pypdf import PdfReader

from collect_sources import KST, ROOT, get, save_json


def main():
    body = BeautifulSoup((ROOT / "data/raw/lsa-decree.html").read_bytes(), "html.parser")
    results = []
    for number in (1, 2):
        link = next(a for a in body.select("a.blu")
                    if re.search(rf"\[별표\s*{number}\]", a.get_text()))
        seq = re.search(r"bylInfoDiv\('([0-9]+)'\)", link["onclick"])[1]
        viewer_url = f"https://www.law.go.kr/LSW/lsBylContentsInfoR.do?bylSeq={seq}&chrClsCd=010202"
        viewer_bytes, _ = get(viewer_url)
        viewer = BeautifulSoup(viewer_bytes, "html.parser")
        file_seq = viewer.select_one("#pdfFlSeq")["value"]
        download_url = f"https://www.law.go.kr/LSW/flDownload.do?flSeq={file_seq}"
        content, _ = get(download_url)
        if not content.startswith(b"%PDF-"):
            raise ValueError("Expected appendix PDF")
        reader = PdfReader(io.BytesIO(content))
        key = f"lsa-decree-appendix-{number}"
        (ROOT / "data/raw" / f"{key}.pdf").write_bytes(content)
        result = {"id": key, "title": link.get_text(" ", strip=True),
                  "viewer_url": viewer_url, "download_url": download_url,
                  "retrieved_at": datetime.now(KST).isoformat(timespec="seconds"),
                  "sha256": hashlib.sha256(content).hexdigest(),
                  "status": "extracted_pending_table_review",
                  "pages": [{"pdf_page": i + 1, "text": p.extract_text() or ""}
                            for i, p in enumerate(reader.pages)]}
        save_json(ROOT / "data/sources" / f"{key}.json", result)
        results.append({k: result[k] for k in ("id", "title", "sha256", "viewer_url", "status")})
        print(key, "pages=", len(result["pages"]), flush=True)
    save_json(ROOT / "data/appendix-manifest.json", results)


if __name__ == "__main__":
    main()
