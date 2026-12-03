"""Offline integrity tests. Passing does not certify legal correctness."""

import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXPIRED_MARK = "[현재 효력 없음 · 2022.12.31.까지만 유효] "  # same as scripts/build_chunks.py


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


class CorpusTests(unittest.TestCase):
    def test_embedding_model_contract(self):
        config = load("app/public/embedding-config.json")
        self.assertEqual(config["modelId"], "onnx-community/embeddinggemma-2-ONNX")
        self.assertRegex(config["revision"], r"^[0-9a-f]{40}$")
        self.assertEqual(config["dimensions"], 768)
        self.assertTrue(config["textOnly"])
        self.assertEqual(config["output"], "sentence_embedding")
        self.assertEqual(config["batchSize"], 1)
        self.assertEqual(config["overflowPolicy"], "reject_and_rechunk")
        self.assertEqual(config["dtype"], "q8")  # q4/WASM lacks GatherBlockQuantized support
        self.assertTrue(config["runtimeVerified"])
        self.assertFalse(config["thresholdCalibrated"])
        self.assertEqual(config["browserBaselineDevice"], "webgpu")

    SEED_IDS = {"LSA-011", "LSA-017", "LSA-018", "LSA-043", "LSA-048", "LSA-050", "LSA-053",
                "LSA-055", "LSA-056", "LSA-060", "LSA-061", "LSA-093", "LSA-094",
                "FIXED-TERM-004", "LSA-DECREE-007-2"}

    def test_corpus_shape_and_unique_ids(self):
        chunks = load("app/public/chunks.json")
        self.assertGreater(len(chunks), 100)
        self.assertEqual(len({c["id"] for c in chunks}), len(chunks))
        self.assertTrue(self.SEED_IDS <= {c["id"] for c in chunks})
        for c in chunks:
            for field in ("id", "text", "url", "section", "source_sha256", "review_status", "source_type"):
                self.assertTrue(c[field], (c["id"], field))
            self.assertGreaterEqual(len(c["text"]), 120, c["id"])
            self.assertLess(len(c["text"]), 2500, c["id"])  # stays far under the 2048-token limit
            self.assertIn(urlparse(c["url"]).hostname, {"www.law.go.kr", "www.moel.go.kr"})
            self.assertNotEqual(c["review_status"], "expert_approved")

    def test_originals_match_snapshots_exactly(self):
        for c in load("app/public/chunks.json"):
            if c["source_type"] != "법령":
                continue
            source = load(f'data/sources/{c["source_id"]}.json')
            texts = []
            for article in c["article"].split(","):
                item = next(a for a in source["articles"] if a["article"] == article)
                self.assertFalse(item["has_future_markup"], c["id"])
                texts.append(item["text"])
            self.assertEqual(c["original_text"], "\n".join(texts), c["id"])
            self.assertEqual(c["source_sha256"], source["sha256"], c["id"])
            if "fragment_text" in c:
                self.assertIn(c["fragment_text"], c["original_text"], c["id"])
                self.assertIn(c["fragment_text"], c["text"], c["id"])
                continue
            # Inline expiry marks are the only additions allowed inside the original body.
            unmarked = c["text"].replace(EXPIRED_MARK, "")
            for text in texts:
                self.assertIn(text, unmarked, c["id"])
            self.assertEqual(c["source_sha256"], source["sha256"], c["id"])

    def test_only_seeds_marked_as_read(self):
        for c in load("app/public/chunks.json"):
            expected = ("source_checked_pending_domain_review" if c["id"] in self.SEED_IDS
                        else "verbatim_extract_unreviewed")
            self.assertEqual(c["review_status"], expected, c["id"])

    def test_groups_are_same_source_and_appendices_verified(self):
        by_id = {c["id"]: c for c in load("app/public/chunks.json")}
        for cid in ("LSA-003-005", "LSA-020-021", "LSA-041-042", "LSA-047-049", "LSA-073-075",
                    "LSA-DECREE-020-021", "RETIREMENT-009-010"):
            self.assertIn(",", by_id[cid]["article"])
            # the ID prefix names the single source the grouped articles came from
            self.assertEqual(by_id[cid]["source_id"].upper(), cid.rsplit("-", 2)[0], cid)
        appx2 = by_id["LSA-DECREE-009-APPX2"]
        self.assertIn("(단시간근로자의 소정근로시간 ÷ 통상 근로자의 소정근로시간)", appx2["text"])
        self.assertTrue(any("PDF" in w for w in appx2["warnings"]))
        self.assertIn("[별표 1]", by_id["LSA-DECREE-007-APPX1"]["text"])
        self.assertIn("제43조부터 제45조까지", by_id["LSA-DECREE-007-APPX1"]["text"])

    def test_expired_extension_not_silently_current(self):
        by_id = {c["id"]: c for c in load("app/public/chunks.json")}
        c = by_id["LSA-053"]
        self.assertIn("2022년 12월 31일까지 유효", c["original_text"])
        self.assertIn("현재 유효한 추가 연장근로 근거로 사용하지 않는다", c["text"])
        # marked right at the expired paragraphs, not only in the top note
        self.assertIn("\n" + EXPIRED_MARK + "③ 상시 30명 미만", c["text"])
        self.assertIn("\n" + EXPIRED_MARK + "⑥ 제3항은", c["text"])
        self.assertNotIn(EXPIRED_MARK, c["original_text"])
        self.assertEqual(sum(ch["text"].count(EXPIRED_MARK) for ch in by_id.values()), 2)
        for cid in ("LSA-DECREE-008-2", "LSA-DECREE-022"):
            self.assertIn("2022년 12월 31일까지 유효", by_id[cid]["original_text"], cid)
            self.assertTrue(by_id[cid]["warnings"], cid)
            self.assertIn("현재 유효한 근거로 사용하지 않는다", by_id[cid]["text"], cid)

    def test_no_old_one_year_contract_clause(self):
        ids = {c["id"] for c in load("app/public/chunks.json")}
        self.assertNotIn("LSA-016", ids)

    def test_corpus_manifest_consistent(self):
        manifest = load("data/corpus-manifest.json")
        chunks = load("app/public/chunks.json")
        self.assertEqual(manifest["chunk_count"], len(chunks))
        self.assertEqual(manifest["skipped"], [])
        self.assertEqual(manifest["unresolved_related"], [])
        self.assertEqual(sum(manifest["status_counts"].values()), len(chunks))
        ids = {c["id"] for c in chunks}
        for c in chunks:
            self.assertTrue(set(c["related_ids"]) <= ids, c["id"])

    def test_source_manifest(self):
        manifest = load("data/source-manifest.json")
        self.assertEqual(manifest["errors"], [])
        self.assertEqual(len(manifest["sources"]), 11)
        for entry in manifest["sources"]:
            source = load(f'data/sources/{entry["id"]}.json')
            self.assertRegex(source["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(source["retrieved_at"].endswith("+09:00"))
            if "articles" in source:
                self.assertGreater(len(source["articles"]), 5)
                self.assertIn("부", source["full_text"])
                self.assertTrue(re.fullmatch(r"\d{8}", source["version_effective_date"]))

    def test_seed_review_lock(self):
        reviews = load("data/seed-source-reviews.json")
        for source, digest in reviews["sha256"].items():
            self.assertEqual(digest, load(f"data/sources/{source}.json")["sha256"])

    def test_b_domain_sources_and_complete_fragments(self):
        chunks = {c["id"]: c for c in load("app/public/chunks.json")}
        for cid in ("EQUAL-EMPLOYMENT-018-2", "EQUAL-EMPLOYMENT-018-3", "EQUAL-EMPLOYMENT-018-4",
                    "EQUAL-EMPLOYMENT-019", "EQUAL-EMPLOYMENT-DECREE-009-4"):
            self.assertIn(cid, chunks)
        article = chunks["EQUAL-EMPLOYMENT-022-2-P1"]
        fragments = [chunks[f"EQUAL-EMPLOYMENT-022-2-P{i}"]["fragment_text"] for i in (1, 2)]
        self.assertEqual("\n".join(fragments), article["original_text"])
        spouse = chunks["EQUAL-EMPLOYMENT-018-4"]
        self.assertIn("최초 3일은 유급", spouse["text"])
        self.assertIn("20일 이내", spouse["text"])
        self.assertIn("최초 4일은 유급", chunks["EQUAL-EMPLOYMENT-018-3"]["text"])
        self.assertIn("별표 3", chunks["EQUAL-EMPLOYMENT-RULE-014-2"]["warnings"][0])

    def test_counsel_not_mislabeled_as_law(self):
        counsel = load("data/sources/moel-fiscal-leave.json")
        self.assertEqual(counsel["source_type"], "공식 인터넷상담")
        self.assertIn("별도의 법적인 효력", counsel["answer"])
        self.assertIsNone(counsel["published_date"])
        self.assertNotIn("question", counsel)

    def test_guide_and_appendices_not_blindly_published(self):
        guide = load("data/sources/moel-guide-2026.json")
        self.assertEqual(guide["page_count"], 270)
        self.assertEqual([p["pdf_page"] for p in guide["pages"]], list(range(1, 271)))
        for number in (1, 2):
            appendix = load(f"data/sources/lsa-decree-appendix-{number}.json")
            self.assertEqual(len(appendix["pages"]), 1)
        chunks = load("app/public/chunks.json")
        self.assertFalse([c["id"] for c in chunks if c["source_id"] == "moel-guide-2026"])
        counsel = [c for c in chunks if c["source_type"] == "공식 인터넷상담"]
        self.assertEqual([c["id"] for c in counsel], ["MOEL-FISCAL-LEAVE-001"])
        self.assertEqual(counsel[0]["source_type"], "공식 인터넷상담")
        self.assertIn("법적 효력을 부여하는 결정·판단이 아님", counsel[0]["text"])
        self.assertTrue(counsel[0]["warnings"])

    def test_c_policies_preserve_selected_pages_and_year(self):
        source = load("data/sources/moel-subsidies-2026.json")
        review = load("data/c-source-reviews.json")
        self.assertEqual(source["sha256"], review["sha256"])
        policies = [c for c in load("app/public/chunks.json") if c.get("domain") == "C"]
        self.assertEqual({c["pdf_page"] for c in policies}, {p["pdf_page"] for p in review["pages"]})
        self.assertTrue(set(review["excluded_pages"]).isdisjoint(c["pdf_page"] for c in policies))
        for c in policies:
            self.assertEqual(c["source_type"], "공식 제도안내")
            self.assertEqual(c["policy_year"], 2026)
            self.assertIsNone(c["application_deadline"])
            self.assertFalse(c["live_availability_checked"])
            self.assertEqual(c["original_text"], source["pages"][c["pdf_page"] - 1]["text"])
            self.assertIn(c["original_text"], c["text"])
            self.assertIn("최신 변경", c["warnings"][0])


if __name__ == "__main__":
    unittest.main()
