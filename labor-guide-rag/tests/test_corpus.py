"""Offline integrity tests. Passing does not certify legal correctness."""

import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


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

    def test_seed_shape_and_unique_ids(self):
        chunks = load("app/public/chunks.json")
        self.assertEqual(len(chunks), 15)
        self.assertEqual(len({c["id"] for c in chunks}), len(chunks))
        for c in chunks:
            for field in ("id", "text", "url", "section", "source_sha256", "review_status"):
                self.assertTrue(c[field], (c["id"], field))
            self.assertGreaterEqual(len(c["text"]), 120)
            self.assertEqual(urlparse(c["url"]).hostname, "www.law.go.kr")

    def test_seed_originals_match_snapshots(self):
        for c in load("app/public/chunks.json"):
            source = load(f'data/sources/{c["source_id"]}.json')
            original = next(a for a in source["articles"] if a["article"] == c["article"])
            self.assertEqual(c["original_text"], original["text"])
            self.assertIn(original["text"], c["text"])
            self.assertEqual(c["source_sha256"], source["sha256"])
            self.assertFalse(original["has_future_markup"])

    def test_expired_extension_not_silently_current(self):
        c = next(c for c in load("app/public/chunks.json") if c["id"] == "LSA-053")
        self.assertIn("2022년 12월 31일까지 유효", c["original_text"])
        self.assertIn("현재 유효한 추가 연장근로 근거로 사용하지 않는다", c["text"])
        self.assertTrue(c["warnings"])

    def test_no_old_one_year_contract_clause(self):
        for file in ("app/public/chunks.json", "data/chunks-candidate.json"):
            self.assertNotIn("LSA-016", {c["id"] for c in load(file)})

    def test_source_manifest(self):
        manifest = load("data/source-manifest.json")
        self.assertEqual(manifest["errors"], [])
        self.assertEqual(len(manifest["sources"]), 8)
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
        self.assertTrue(all(c["source_type"] == "법령" for c in load("app/public/chunks.json")))

    def test_broad_candidates_separate_from_seed(self):
        candidates = load("data/chunks-candidate.json")
        self.assertGreater(len(candidates), 80)
        self.assertEqual(len(candidates), len({c["id"] for c in candidates}))
        self.assertEqual(len({c["source_id"] for c in candidates}), 7)
        review = load("data/chunk-review-queue.json")
        self.assertEqual(review["candidate_count"], len(candidates))
        self.assertEqual(len(review["deferred"]), 27)
        self.assertTrue(all(c["review_status"] != "expert_approved" for c in candidates))


if __name__ == "__main__":
    unittest.main()
