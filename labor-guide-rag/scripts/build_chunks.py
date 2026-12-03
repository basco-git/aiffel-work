"""Build the A+B-domain corpus from collected official snapshots.

Rules: verbatim official text only (no paraphrase, no added legal content).
Short provisions are grouped with same-source topical neighbours; nothing is
merged across different laws. Expiry notes are kept and flagged. Chunks are
machine-extracted and matched to the snapshots; only a human/expert review can
move them beyond `verbatim_extract_unreviewed`.
No embeddings are generated here (see app/embed-docs-browser-path.mjs).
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
    "equal-employment": "2 3 7 8 9 10 11 12 13 14 14-2 18 18-2 18-3 18-4 19 19-2 19-3 19-4 19-5 19-6 22-2 22-3 22-4 33 37 39".split(),
    "equal-employment-decree": "2 3 9-2 9-3 9-4 10 11 12 13 14 15 15-2 15-3 15-4 16-2 16-3 16-4 16-5 16-6 16-7 16-8 16-9 16-10 16-11 19".split(),
    "equal-employment-rule": "5-2 9 14-2 14-3 14-4 15".split(),
}
SELECTED["lsa"] += ["65", "72", "74-2"]
SELECTED["lsa-decree"] += ["43", "43-2"]
# Topical groups of short provisions: same source only, replacing the singles.
GROUPS = {
    "LSA-003-005": ("lsa", ["3", "4", "5"]),
    "LSA-020-021": ("lsa", ["20", "21"]),
    "LSA-041-042": ("lsa", ["41", "42"]),
    "LSA-047-049": ("lsa", ["47", "49"]),
    "LSA-073-075": ("lsa", ["73", "75"]),
    "LSA-DECREE-020-021": ("lsa-decree", ["20", "21"]),
    "RETIREMENT-009-010": ("retirement", ["9", "10"]),
    "EQUAL-EMPLOYMENT-009-010": ("equal-employment", ["9", "10"]),
    "EQUAL-EMPLOYMENT-012-013": ("equal-employment", ["12", "13"]),
}
# Provisions bundled with their official appendix (kept as one legal unit).
APPENDIX_UNITS = {
    "LSA-DECREE-007-APPX1": ("lsa-decree", "7", "lsa-decree-appendix-1", 1),
    "LSA-DECREE-009-APPX2": ("lsa-decree", "9", "lsa-decree-appendix-2", 2),
}
EXPIRED_NOTE = ("시점 주의: 원문 말미의 주석에 따라 법 제53조제3항에 관한 부분은 "
                "2022년 12월 31일까지만 유효했다. 해당 부분을 현재 유효한 근거로 사용하지 않는다.")
# Inline expiry marks (experiment 5): a note only at the top was not enough for the
# small model, which read the expired paragraph body as current law. The mark is put
# right before the expired paragraph in `text` only; `original_text` stays verbatim.
EXPIRED_MARK = "[현재 효력 없음 · 2022.12.31.까지만 유효] "
INLINE_EXPIRED = {("lsa", "53"): ["③", "⑥"]}
RELATIONS = {  # id -> related ids (resolved against the final corpus)
    "LSA-011": ["LSA-DECREE-007-APPX1", "LSA-DECREE-007-2"],
    "LSA-017": ["LSA-DECREE-008", "LSA-DECREE-008-2", "FIXED-TERM-017"],
    "LSA-018": ["LSA-DECREE-009-APPX2", "FIXED-TERM-006"],
    "LSA-026": ["LSA-RULE-004"],
    "LSA-048": ["LSA-DECREE-027", "LSA-DECREE-027-2"],
    "LSA-053": ["LSA-050", "LSA-059", "LSA-RULE-009", "LSA-DECREE-008-2"],
    "LSA-055": ["LSA-DECREE-030", "LSA-018"],
    "LSA-056": ["LSA-011", "LSA-DECREE-006"],
    "LSA-060": ["LSA-011", "LSA-018", "LSA-061", "LSA-062", "LSA-DECREE-009-APPX2",
                "LSA-DECREE-033", "MOEL-FISCAL-LEAVE-001"],
    "LSA-063": ["LSA-DECREE-034", "LSA-RULE-010"],
    "LSA-094": ["LSA-093", "LSA-RULE-015"],
    "LSA-028": ["LSA-RULE-005"],
    "FIXED-TERM-004": ["FIXED-TERM-003", "FIXED-TERM-DECREE-003"],
    "MOEL-FISCAL-LEAVE-001": ["LSA-060", "LSA-061", "LSA-094", "RETIREMENT-009-010"],
}


def kst_label(source):
    return json.loads((ROOT / f"data/sources/{source}.json").read_text(encoding="utf-8"))


def chunk_id(source, article):
    head = article.split("-")
    return source.upper() + "-" + head[0].zfill(3) + ("-" + head[1] if len(head) > 1 else "")


def article_text(data, article):
    return next(a for a in data["articles"] if a["article"] == article)


def label(text):
    return re.match(r"제\d+조(?:의\d+)?\([^)]*\)", text)[0]


def make_chunk(cid, source, articles, status, extra_text="", extra_label=None):
    data = kst_label(source)
    items = [article_text(data, a) for a in articles]
    for it in items:
        if it["has_future_markup"]:
            raise ValueError(f"Future provision requires review: {source}:{it['article']}")
    originals = [it["text"] for it in items]
    labels = [label(o) for o in originals] + ([extra_label] if extra_label else [])
    warnings = []
    joined = "\n".join(originals)
    if source == "equal-employment-rule" and "14-2" in articles:
        warnings.append("자료 범위 주의: 이 조문이 인용하는 별표 3의 질환 목록은 아직 수집하지 않았다. 특정 진단명이 배우자 돌봄 육아휴직 대상인지 이 청크만으로 판단하지 않는다.")
    if source == "equal-employment-rule" and "14-4" in articles:
        warnings.append("자료 범위 주의: 인용된 장애인복지법 시행규칙 별표 1은 미수집이다. 개별 장애의 해당 여부는 이 자료만으로 판단하지 않는다.")
    if source == "lsa" and "65" in articles:
        warnings.append("자료 범위 주의: 대통령령의 금지 직종 별표는 미수집이다. 특정 직무의 사용 금지 여부는 추가 원문 확인이 필요하다.")
    if source == "lsa" and "53" in articles:
        warnings.append("시점 주의: 아래 제53조제3항·제6항은 원문 말미에 2022년 12월 31일까지 유효하다고 명시되어 있으므로 현재 유효한 추가 연장근로 근거로 사용하지 않는다.")
    elif "법 제53조제3항에 관한 부분은 2022년 12월 31일까지 유효함" in joined:
        warnings.append(EXPIRED_NOTE)
    if source == "lsa" and "55" in articles:
        warnings.append("참고: 제55조 원문 말미의 시행일 단계 규정은 2020·2021·2022년 날짜이며, 수집일(2026-12-03) 기준 이미 도래한 날짜이다.")
    header = f"{data['title']} · {' · '.join(labels)} · 원문 발췌"
    body = "\n\n".join(originals + ([extra_text] if extra_text else []))
    for article in articles:
        for para in INLINE_EXPIRED.get((source, article), []):
            if body.count("\n" + para + " ") != 1:
                raise ValueError(f"Expired paragraph {para} not found exactly once: {source}:{article}")
            body = body.replace("\n" + para + " ", "\n" + EXPIRED_MARK + para + " ")
    if len(header) + len(body) < 125:
        # Context from the text itself only: provisions/laws the original cites.
        cited = []
        for ref in re.findall(r"「[^」]+」|(?<!\S)(?:법 )?제\d+조(?:의\d+)?", joined):
            ref = ref.strip()
            if ref not in cited and not any(ref.replace("법 ", "") in l for l in labels):
                cited.append(ref)
        if cited:
            header += " · 원문이 인용한 규정: " + ", ".join(cited)
    text = header + "\n" + ("\n".join(warnings) + "\n" if warnings else "") + body
    return {
        "id": cid, "text": text, "url": data["body_url"], "section": f"{data['title']} {' · '.join(labels)}",
        "source_id": source, "source_type": "법령", "institution": "국가법령정보센터",
        "article": ",".join(articles), "source_title": data["title"],
        "version_effective_date": data["version_effective_date"],
        "retrieved_at": data["retrieved_at"], "source_sha256": data["sha256"],
        "original_text": "\n".join(originals), "warnings": warnings, "review_status": status,
        "related_ids": [],
        "limitations": ["법령 버전 시행일은 이 조문 자체의 최초 시행일과 다를 수 있음",
                        "기계 추출한 원문 그대로이며 사람이 읽고 검토하기 전 단계일 수 있음"],
    }


def appendix_chunk(cid, source, article, appendix_id, number):
    data = kst_label(source)
    appendix = kst_label(appendix_id)
    page = appendix["pages"][0]["text"].strip()
    warnings = []
    if number == 2:
        lines = page.split("\n")
        hits = [i for i, l in enumerate(lines) if l.startswith("통상 근로자의 연차휴가일수")]
        if len(hits) != 1:
            raise ValueError("Appendix 2 formula line not found exactly once")
        lines[hits[0]] = "통상 근로자의 연차휴가일수 × (단시간근로자의 소정근로시간 ÷ 통상 근로자의 소정근로시간) × 8시간"
        page = "\n".join(lines)
        warnings.append("표기 주의: PDF의 분수식은 텍스트 추출 시 순서가 섞여, 공식 PDF 화면과 대조해 ÷ 표기로 옮겼다. 계산에 쓰기 전 원문 PDF로 확인한다.")
    chunk = make_chunk(cid, source, [article], "verbatim_extract_unreviewed",
                       extra_text=page, extra_label=f"별표 {number}")
    chunk["warnings"] += warnings
    if warnings:
        head, _, rest = chunk["text"].partition("\n")
        chunk["text"] = head + "\n" + "\n".join(warnings) + "\n" + rest
    chunk["appendix_id"] = appendix_id
    chunk["appendix_sha256"] = appendix["sha256"]
    chunk["appendix_pdf_url"] = appendix["download_url"]
    chunk["section"] += "(별표 포함)"
    return chunk


def counsel_chunk():
    c = kst_label("moel-fiscal-leave")
    label_text = ("고용노동부 빠른인터넷상담 답변 · 입사일·회계연도 기준 연차 부여와 퇴직 정산 "
                  "(행정해석을 참조한 안내이며 법적 효력을 부여하는 결정·판단이 아님, 게시일 미확인)")
    return {
        "id": "MOEL-FISCAL-LEAVE-001", "text": label_text + "\n" + c["answer"], "url": c["url"],
        "section": "고용노동부 빠른인터넷상담 · 입사일·회계연도 기준 연차 부여와 퇴직 정산",
        "source_id": "moel-fiscal-leave", "source_type": "공식 인터넷상담", "institution": c["institution"],
        "article": "", "source_title": c["title"], "version_effective_date": "게시일 미확인",
        "retrieved_at": c["retrieved_at"], "source_sha256": c["sha256"], "original_text": c["answer"],
        "warnings": ["법령이 아닌 인터넷상담 답변이다. 별도의 법적 효력을 부여하는 결정이나 판단이 아니며, 인용된 과거 회시의 원문과 이후 변경 여부는 확인하지 않았다."],
        "review_status": "verbatim_extract_unreviewed", "related_ids": [],
        "limitations": ["게시일을 화면에서 확인하지 못함", "개별 사실관계에 따라 해석이 달라질 수 있음"],
    }


def policy_chunks():
    """Only explicitly selected, visually compared official booklet pages.

    Keep the page text verbatim and the source PDF hash locked. These are dated
    programme summaries, never current eligibility decisions or law articles.
    """
    source = kst_label("moel-subsidies-2026")
    review = json.loads((ROOT / "data/c-source-reviews.json").read_text(encoding="utf-8"))
    if source["sha256"] != review["sha256"]:
        raise ValueError("C booklet changed: visually recheck selected pages before building")
    chunks = []
    for selection in review["pages"]:
        number = selection["pdf_page"]
        original = source["pages"][number - 1]["text"]
        title = selection["topics"]
        warnings = [
            "시점·범위 주의: 2026년 고용장려금 안내책자 발췌다. 수집일 현재의 최신 변경, 접수 마감·잔여예산·개별 자격은 실시간 확인하지 않았다. 신청 전 고용24 또는 관할 고용센터에서 재확인한다.",
            "지원액은 확정 지급액이 아니라 원문에 적힌 상한·요건·지원기간에 따른다. 근로자 급여와 사업주 지원금을 구분하고, 다른 지원금과의 중복 가능성을 추측하지 않는다.",
        ]
        if number == 9:
            warnings.append("원문 표기 주의: 정규직 전환 표의 금액·한도 행에도 '지원기간'이라고 표기되어 있다. 행 내용과 원본 PDF를 대조해야 하며 표제만으로 기간을 추정하지 않는다.")
        section = f"2026년 고용장려금 · {title} · PDF {number}쪽"
        chunks.append({
            "id": f"MOEL-SUBSIDY-2026-P{number:03}",
            "text": section + "\n" + "\n".join(warnings) + "\n" + original,
            "url": source["url"] + f"#page={number}", "section": section,
            "source_id": source["id"], "source_type": "공식 제도안내", "institution": source["institution"],
            "article": "", "source_title": source["title"],
            "version_effective_date": "2026년 안내책자 (법령 시행일 아님)",
            "retrieved_at": source["retrieved_at"], "source_sha256": source["sha256"],
            "original_text": original, "warnings": warnings, "review_status": "verbatim_extract_unreviewed",
            "related_ids": [], "limitations": source["limitations"], "policy_year": 2026,
            "domain": "C", "pdf_page": number, "applicant": "제도별 사업주·근로자 구분은 본문 참조",
            "application_deadline": None, "live_availability_checked": False,
        })
    return chunks


def build():
    grouped = {(src, a) for _, (src, arts) in GROUPS.items() for a in arts}
    appended = {(src, art) for _, (src, art, _, _) in APPENDIX_UNITS.items()}
    chunks = []
    for source, articles in SELECTED.items():
        for article in articles:
            if (source, article) in grouped or (source, article) in appended:
                continue
            status = ("source_checked_pending_domain_review" if article in SEED.get(source, [])
                      else "verbatim_extract_unreviewed")
            try:
                chunks.append(make_chunk(chunk_id(source, article), source, [article], status))
            except (ValueError, StopIteration) as exc:
                chunks.append({"id": chunk_id(source, article), "skipped": str(exc)})
    for cid, (source, articles) in GROUPS.items():
        chunks.append(make_chunk(cid, source, articles, "verbatim_extract_unreviewed"))
    for cid, spec in APPENDIX_UNITS.items():
        chunks.append(appendix_chunk(cid, *spec))
    chunks.append(counsel_chunk())
    chunks.extend(policy_chunks())
    # Family-care article is too long for one passage. Keep its exact original
    # in provenance, but embed two contiguous paragraph fragments (no paraphrase).
    split_chunks = []
    for c in chunks:
        if c["id"] != "EQUAL-EMPLOYMENT-022-2":
            split_chunks.append(c)
            continue
        original = c["original_text"]
        start = original.index("\n⑤ ")
        for number, (body, paragraph_label) in enumerate([
            (original[:start], "제1항~제4항 · 사유·사용기간"),
            (original[start + 1:], "제5항~제10항 · 연장 사유·보호·절차"),
        ], 1):
            fragment = dict(c)
            fragment.update(id=f"{c['id']}-P{number}", fragment_text=body,
                            section=f"{c['section']} ({paragraph_label})",
                            text=f"{c['section']} · {paragraph_label} · 원문 발췌\n{body}")
            fragment["limitations"] = c["limitations"] + ["같은 조문을 두 청크로 분할했다. 다른 항의 조건·예외도 확인해야 한다."]
            split_chunks.append(fragment)
    chunks = split_chunks
    skipped = [c for c in chunks if "skipped" in c]
    chunks = [c for c in chunks if "skipped" not in c]
    ids = {c["id"] for c in chunks}
    unresolved = []
    for c in chunks:
        wanted = RELATIONS.get(c["id"], [])
        c["related_ids"] = [r for r in wanted if r in ids]
        unresolved += [{"id": c["id"], "missing_related": r} for r in wanted if r not in ids]
    chunks.sort(key=lambda c: (c["source_id"], c["id"]))
    return chunks, skipped, unresolved


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    reviews = json.loads((ROOT / "data/seed-source-reviews.json").read_text(encoding="utf-8"))
    chunks, skipped, unresolved = build()
    for src, digest in reviews["sha256"].items():
        if kst_label(src)["sha256"] != digest:
            raise ValueError(f"{src}: source changed since seed review; recheck before publishing")
    short = [c["id"] for c in chunks if len(c["text"]) < 120]
    if short or len({c["id"] for c in chunks}) != len(chunks):
        raise ValueError(f"Chunks under 120 chars or duplicate IDs: {short}")
    seeds = {chunk_id(s, a) for s, arts in SEED.items() for a in arts}
    if not seeds <= {c["id"] for c in chunks}:
        raise ValueError("Seed chunk missing from corpus")
    write(ROOT / "app/public/chunks.json", chunks)
    by_source = {}
    for c in chunks:
        by_source.setdefault(c["source_id"], []).append(c["id"])
    write(ROOT / "data/corpus-manifest.json", {
        "chunk_count": len(chunks), "seed_ids": sorted(seeds),
        "by_source": {k: len(v) for k, v in by_source.items()},
        "status_counts": {s: sum(c["review_status"] == s for c in chunks) for s in {c["review_status"] for c in chunks}},
        "skipped": skipped, "unresolved_related": unresolved,
        "groups": {k: v[1] for k, v in GROUPS.items()},
        "notes": ["Machine-extracted verbatim text; only seed chunks were read by the author.",
                  "Guide PDF (270 pages) is not chunked: extracted text has layout/control-character problems.",
                  "Nothing here is expert-reviewed legal advice."]})
    print(f"chunks={len(chunks)}, skipped={len(skipped)}, unresolved_related={len(unresolved)}, by_source={ {k: len(v) for k, v in by_source.items()} }")


if __name__ == "__main__":
    main()
