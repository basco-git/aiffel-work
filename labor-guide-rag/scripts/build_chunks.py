"""Build 15 source-checked seed chunks and a broader A-domain review queue.

No embeddings are generated here. Candidate chunks must not be mistaken for
legally approved production data. Preserve article bodies and expiry notices.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = {"lsa": "11 17 18 43 48 50 53 55 56 60 61 93 94".split(),
        "fixed-term": ["4"], "lsa-decree": ["7-2"]}
SELECTED = {
    "lsa": "2 3 4 5 11 14 15 17 18 19 20 21 22 23 24 25 26 27 28 30 31 34 36 37 39 41 42 43 45 46 47 48 49 50 51 51-2 51-3 52 53 54 55 56 57 58 59 60 61 62 63 69 70 71 73 74 75 76-2 76-3 93 94 95 96 97".split(),
    "lsa-decree": "2 6 7 7-2 8 8-2 9 10 17 18 19 20 21 22 23 25 26 27 27-2 28 28-2 29 30 31 33 34".split(),
    "lsa-rule": "2 3 4 5 8 8-2 9 10 15".split(),
    "fixed-term": "2 3 4 5 6 7 8 9 17".split(),
    "fixed-term-decree": "2 3 4".split(),
    "minimum-wage": "3 5 5-2 6 6-2 7 10 11".split(),
    "retirement": "3 4 8 9 10 11 15 20".split(),
}
RELATIONS = {
    ("lsa", "11"): [("lsa-decree", "7"), ("lsa-decree", "7-2")],
    ("lsa", "17"): [("lsa-decree", "8"), ("lsa-decree", "8-2"), ("fixed-term", "17")],
    ("lsa", "18"): [("lsa-decree", "9"), ("fixed-term", "6")],
    ("lsa", "26"): [("lsa-rule", "4")],
    ("lsa", "48"): [("lsa-decree", "27"), ("lsa-decree", "27-2")],
    ("lsa", "53"): [("lsa", "50"), ("lsa", "59"), ("lsa-rule", "9")],
    ("lsa", "55"): [("lsa-decree", "30"), ("lsa", "18")],
    ("lsa", "56"): [("lsa", "11"), ("lsa-decree", "6")],
    ("lsa", "60"): [("lsa", "11"), ("lsa", "18"), ("lsa", "61"), ("lsa", "62")],
    ("lsa", "63"): [("lsa-decree", "34"), ("lsa-rule", "10")],
    ("lsa", "94"): [("lsa", "93"), ("lsa-rule", "15")],
    ("fixed-term", "4"): [("fixed-term", "3"), ("fixed-term-decree", "3")],
}


def chunk_id(source, article):
    return source.upper() + "-" + article.split("-")[0].zfill(3) + (
        "-" + article.split("-")[1] if "-" in article else "")


def make_chunk(source, article, source_checked=False):
    data = json.loads((ROOT / f"data/sources/{source}.json").read_text(encoding="utf-8"))
    if source_checked:
        reviews = json.loads((ROOT / "data/seed-source-reviews.json").read_text(encoding="utf-8"))
        if reviews["sha256"].get(source) != data["sha256"]:
            raise ValueError(f"{source}: source changed since review; recheck before publishing seed")
    item = next(a for a in data["articles"] if a["article"] == article)
    if item["has_future_markup"]:
        raise ValueError(f"Future provision requires review: {source}:{article}")
    original = item["text"]
    title_match = re.match(r"제\d+조(?:의\d+)?\(([^)]+)\)", original)
    section = data["title"] + " " + (title_match[0] if title_match else original.split("\n")[0])
    warnings = []
    if source == "lsa" and article == "53":
        warnings.append("시점 주의: 아래 제53조제3항·제6항은 원문 말미에 2022년 12월 31일까지 유효하다고 명시되어 있으므로 현재 유효한 추가 연장근로 근거로 사용하지 않는다.")
    if "까지 유효" in original and not warnings:
        warnings.append("유효기간 제한이 포함된 원문이다. 현재 적용 여부를 부칙과 대조하기 전 단정하지 않는다.")
    text = data["title"] + " 원문 발췌\n" + "\n".join(warnings + [original])
    return {
        "id": chunk_id(source, article), "text": text,
        "url": data["body_url"], "section": section,
        "source_id": source, "source_type": "법령", "institution": "국가법령정보센터",
        "article": article, "source_title": data["title"],
        "version_effective_date": data["version_effective_date"],
        "retrieved_at": data["retrieved_at"], "source_sha256": data["sha256"],
        "original_text": original, "warnings": warnings,
        "review_status": "source_checked_pending_domain_review" if source_checked else "pending_source_and_domain_review",
        "related_ids": [chunk_id(s, a) for s, a in RELATIONS.get((source, article), [])],
        "limitations": ["법령 버전 시행일은 이 조문 자체의 최초 시행일과 다를 수 있음",
                        "관련 ID는 확장 코퍼스에만 존재하거나 검토 대기일 수 있음"],
    }


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    seed = [make_chunk(s, a, True) for s, articles in SEED.items() for a in articles]
    if len(seed) != 15 or any(len(c["text"]) < 120 for c in seed):
        raise ValueError("Seed corpus must contain 15 chunks, each >= 120 chars")
    candidates, deferred = [], []
    for source, articles in SELECTED.items():
        for article in articles:
            try:
                chunk = make_chunk(source, article, article in SEED.get(source, []))
                if len(chunk["original_text"]) < 120:
                    deferred.append({"id": chunk["id"], "reason": "원문이 120자 미만: 동일 주제 맥락과의 결합을 검토해야 함"})
                else:
                    candidates.append(chunk)
            except (ValueError, StopIteration) as exc:
                deferred.append({"id": chunk_id(source, article), "reason": str(exc)})
    write(ROOT / "app/public/chunks.json", seed)
    write(ROOT / "data/chunks-candidate.json", candidates)
    write(ROOT / "data/chunk-review-queue.json", {
        "seed_count": len(seed), "candidate_count": len(candidates),
        "deferred": deferred,
        "notes": ["Seed is for pipeline validation, not complete A coverage.",
                  "Candidates are NOT automatically published to app/public.",
                  "Guide and appendices require layout/addenda review before chunking."]})
    print(f"seed={len(seed)}, candidates={len(candidates)}, deferred={len(deferred)}")


if __name__ == "__main__":
    main()
