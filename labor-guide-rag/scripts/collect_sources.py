"""Collect public official law snapshots and a page-indexed MOEL guide.

Run: python scripts/collect_sources.py [--guide]
No API credentials needed; uses the public viewer's own body endpoint.
Snapshots are evidence for review, not automatically approved RAG chunks.
"""

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
KST = timezone(timedelta(hours=9))
LAWS = {
    "lsa": "근로기준법",
    "lsa-decree": "근로기준법 시행령",
    "lsa-rule": "근로기준법 시행규칙",
    "fixed-term": "기간제 및 단시간근로자 보호 등에 관한 법률",
    "fixed-term-decree": "기간제 및 단시간근로자 보호 등에 관한 법률 시행령",
    "minimum-wage": "최저임금법",
    "retirement": "근로자퇴직급여 보장법",
}
GUIDE_PAGE = "https://www.moel.go.kr/local/busan/info/dataroom/view.do?bbs_seq=20260700777"
GUIDE_FILE = "https://www.moel.go.kr/local/busan/common/downloadFile.do?file_seq=20260701335&bbs_seq=20260700777&bbs_id=LOCAL5"


def get(url):
    req = Request(url, headers={"User-Agent": "LaborGuideRAG-Education/0.1"})
    with urlopen(req, timeout=90) as response:
        return response.read(), response.headers.get("Content-Type", "")


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def collect_law(key, name):
    landing_url = "https://www.law.go.kr/법령/" + name.replace(" ", "")
    landing_bytes, _ = get(quote(landing_url, safe=":/?=&"))
    landing = BeautifulSoup(landing_bytes, "html.parser")

    def value(selector):
        node = landing.select_one(selector)
        if node is None or not node.get("value"):
            raise ValueError(f"{name}: missing {selector}; viewer changed")
        return node["value"]

    seq = value("#lsiSeq")
    effective = value("#frm_efYd")
    law_id = value("#lsId")
    body_url = "https://www.law.go.kr/LSW/lsInfoR.do?" + urlencode({
        "lsiSeq": seq, "efYd": effective, "ancYnChk": "0",
        "chrClsCd": "010202", "efGubun": "Y",
    })
    body_bytes, _ = get(body_url)
    body = BeautifulSoup(body_bytes, "html.parser")
    articles = []
    seen = set()
    for node in body.select(".lawcon"):
        control = node.select_one('input[name="joNoList"]')
        if control is None:
            continue
        paragraphs = [re.sub(r"\s+", " ", p.get_text("", strip=False)).strip()
                      for p in node.find_all("p", recursive=False)]
        text = "\n".join(p for p in paragraphs if p)
        match = re.match(r"제(\d+)조(?:의(\d+))?", text)
        if not match:
            raise ValueError(f"Unrecognized article: {text[:100]}")
        article_key = match[1] + ("-" + match[2] if match[2] else "")
        if article_key in seen:
            raise ValueError(f"Duplicate article {name} {article_key}")
        seen.add(article_key)
        articles.append({"article": article_key, "text": text,
                         "viewer_control": control.get("value"),
                         "has_future_markup": bool(node.select(".babl"))})
    if len(articles) < 5:
        raise ValueError(f"{name}: body extraction failed")
    for node in body.select("script,style"):
        node.decompose()
    full_text = body.get_text("\n", strip=True)
    stamp = datetime.now(KST).isoformat(timespec="seconds")
    snapshot = {
        "id": key, "title": name, "law_id": law_id, "lsi_seq": seq,
        "version_effective_date": effective,
        "retrieved_at": stamp, "landing_url": landing_url, "body_url": body_url,
        "sha256": hashlib.sha256(body_bytes).hexdigest(),
        "status": "extracted_pending_legal_review",
        "limitations": ["Version date is not each article's original effective date.",
                        "Historical and future provisions require addenda review.",
                        "Appendix labels do not imply appendix body was downloaded."],
        "articles": articles,
        "full_text": full_text,
    }
    save_json(ROOT / "data/sources" / f"{key}.json", snapshot)
    raw = ROOT / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / f"{key}.html").write_bytes(body_bytes)
    print(f"{key}: {name}, version={effective}, articles={len(articles)}", flush=True)
    return {k: snapshot[k] for k in ("id", "title", "version_effective_date", "retrieved_at", "body_url", "sha256", "status")}


def collect_guide():
    from pypdf import PdfReader
    import io

    content, content_type = get(GUIDE_FILE)
    if not content.startswith(b"%PDF-"):
        raise ValueError(f"Guide is not PDF: {content_type}")
    raw = ROOT / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "moel-guide-2026.pdf").write_bytes(content)
    reader = PdfReader(io.BytesIO(content))
    pages = [{"pdf_page": i + 1, "text": page.extract_text() or ""}
             for i, page in enumerate(reader.pages)]
    stamp = datetime.now(KST).isoformat(timespec="seconds")
    value = {"id": "moel-guide-2026", "title": "2026년 노무관리 가이드북",
             "landing_url": GUIDE_PAGE, "download_url": GUIDE_FILE,
             "retrieved_at": stamp, "sha256": hashlib.sha256(content).hexdigest(),
             "page_count": len(pages), "status": "extracted_pending_legal_review",
             "limitations": ["PDF page index is not necessarily printed page number.",
                             "Tables and reading order require visual verification.",
                             "Publication year does not prove current legal accuracy."],
             "pages": pages}
    save_json(ROOT / "data/sources/moel-guide-2026.json", value)
    print(f"guide: pages={len(pages)}, chars={sum(len(p['text']) for p in pages)}", flush=True)
    return {k: value[k] for k in ("id", "title", "retrieved_at", "sha256", "page_count", "status")}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--guide", action="store_true")
    args = parser.parse_args()
    results, errors = [], []
    for key, name in LAWS.items():
        try:
            results.append(collect_law(key, name))
        except Exception as exc:
            errors.append({"id": key, "error": str(exc)})
            print(f"ERROR {key}: {exc}", flush=True)
    if args.guide:
        try:
            results.append(collect_guide())
        except Exception as exc:
            errors.append({"id": "moel-guide-2026", "error": str(exc)})
            print(f"ERROR guide: {exc}", flush=True)
    save_json(ROOT / "data/source-manifest.json", {"sources": results, "errors": errors})
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
