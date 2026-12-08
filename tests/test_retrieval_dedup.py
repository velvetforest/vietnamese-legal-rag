"""team1_data.retrieval.dedup: khử Khoản trùng nguyên văn giữa hai phiên bản văn bản trong top-k."""

import unittest

from team1_data.evaluation.core import equivalence
from team1_data.retrieval.bm25 import BM25Retriever
from team1_data.retrieval.dedup import DuplicateFilter, duplicate_key
from team1_data.retrieval.hybrid import HybridRetriever
from team1_data.retrieval.priors import RetrievalPriors

NUMBERS = {"luat-59": "59/2020/QH14", "vbhn-67": "67/VBHN-VPQH", "luat-17": "17/2023/QH15"}
TEXT = {1: "1. Giám đốc phải có năng lực hành vi dân sự đầy đủ.", 2: "2. Giám đốc có quyền tổ chức thực hiện.",
        3: "3. Giám đốc có nghĩa vụ báo cáo.", 9: "9. Chính phủ quy định chi tiết Điều này."}


def row(chunk_id, score, content=None):
    doc, article, clause = chunk_id.split("__")[:3]
    k = int(clause[1:])
    return {"chunk_id": chunk_id, "document_id": doc, "article_id": article, "clause": f"Khoản {k}",
            "content": content or TEXT[k], "score": score, "rank": 0}


def corpus():
    """luat-59 và vbhn-67 trùng 3 Khoản (phiên bản của nhau); luat-17 chỉ trùng câu mẫu Khoản 9."""
    out = [row(f"{d}__dieu-82__k{k}__0", 0) for d in ("luat-59", "vbhn-67") for k in (1, 2, 3)]
    out += [row(f"{d}__dieu-82__k9__0", 0) for d in ("luat-59", "luat-17")]
    return [dict(c, chunk_index=0, document_number=NUMBERS[c["document_id"]]) for c in out]


def priors(dedup=True):
    return RetrievalPriors(NUMBERS, [], dedup=DuplicateFilter.from_chunks(corpus(), 3) if dedup else None)


class DuplicateFilterTest(unittest.TestCase):
    def test_key_normalizes_unicode_space_and_case(self):
        a = row("luat-59__dieu-82__k1__0", 0, "1. Giám  đốc\nPHẢI có")
        b = row("vbhn-67__dieu-82__k1__0", 0, "1. Giám đốc phải có ")
        self.assertEqual(duplicate_key(a), duplicate_key(b))
        self.assertNotEqual(duplicate_key(a), duplicate_key(dict(b, clause="Khoản 2")))

    def test_evaluation_equivalence_uses_the_same_key(self):
        eq = equivalence(corpus())
        self.assertEqual(eq["vbhn-67__dieu-82__k1"], eq["luat-59__dieu-82__k1"])

    def test_version_pairs_need_enough_shared_clauses(self):
        f = DuplicateFilter.from_chunks(corpus(), 3)
        self.assertTrue(f.is_version_pair("vbhn-67", "luat-59"))
        self.assertFalse(f.is_version_pair("luat-59", "luat-17"))  # chỉ trùng câu mẫu
        with self.assertRaises(ValueError):
            DuplicateFilter.from_chunks(corpus(), 0)

    def test_consolidated_documents_come_from_document_number(self):
        f = DuplicateFilter.from_chunks(corpus(), 3)
        self.assertEqual(f.consolidated, {"vbhn-67"})

    def test_original_is_kept_when_consolidated_copy_is_not_a_candidate(self):
        rows = [row("luat-59__dieu-82__k1__0", 0.9), row("luat-59__dieu-82__k2__0", 0.8)]
        out = priors().rescore("Giám đốc?", rows)
        self.assertEqual([r["chunk_id"] for r in out], ["luat-59__dieu-82__k1__0", "luat-59__dieu-82__k2__0"])

    def test_named_original_is_not_replaced_by_consolidated_copy(self):
        rows = [row("luat-59__dieu-82__k1__0", 0.9), row("vbhn-67__dieu-82__k1__0", 0.8)]
        out = priors().rescore("khoản 1 Điều 82 Luật 59/2020/QH14 quy định gì?", rows)
        self.assertEqual([r["chunk_id"] for r in out], ["luat-59__dieu-82__k1__0"])

    def test_keeps_one_copy_per_group_and_backfills(self):
        rows = [row("luat-59__dieu-82__k1__0", 0.9), row("vbhn-67__dieu-82__k1__0", 0.8),
                row("vbhn-67__dieu-82__k2__0", 0.7), row("luat-59__dieu-82__k2__0", 0.6),
                row("vbhn-67__dieu-82__k3__0", 0.5)]
        out = priors().rescore("Giám đốc có quyền gì?", rows)[:3]
        self.assertEqual([r["chunk_id"] for r in out],
                         ["vbhn-67__dieu-82__k1__0", "vbhn-67__dieu-82__k2__0", "vbhn-67__dieu-82__k3__0"])
        self.assertEqual([r["rank"] for r in out], [1, 2, 3])
        self.assertEqual([r["score"] for r in out], [0.9, 0.7, 0.5])  # bản VBHN nhận điểm của chỗ bản Luật 59
        self.assertEqual(len(priors(dedup=False).rescore("Giám đốc có quyền gì?", rows)), 5)

    def test_boilerplate_shared_by_unrelated_laws_is_kept(self):
        rows = [row("luat-59__dieu-82__k9__0", 0.9), row("luat-17__dieu-82__k9__0", 0.8)]
        self.assertEqual(len(priors().rescore("Ai quy định chi tiết?", rows)), 2)

    def test_named_documents_are_never_dropped(self):
        rows = [row("luat-59__dieu-82__k1__0", 0.9), row("vbhn-67__dieu-82__k1__0", 0.8)]
        both = priors().rescore("So sánh khoản 1 Điều 82 Luật 59/2020/QH14 với 67/VBHN-VPQH", rows)
        self.assertEqual(len(both), 2)
        # Chỉ nêu VBHN 67: bản VBHN được ưu tiên ×8 nên đứng trước, bản Luật 59 bị bỏ.
        one = priors().rescore("khoản 1 Điều 82 văn bản 67/VBHN-VPQH quy định gì?", rows)
        self.assertEqual([r["chunk_id"] for r in one], ["vbhn-67__dieu-82__k1__0"])

    def test_bm25_and_hybrid_cut_top_k_after_dedup(self):
        ids = ["luat-59__dieu-82__k1__0", "vbhn-67__dieu-82__k1__0", "vbhn-67__dieu-82__k2__0"]

        class Branch:
            def _search(self, question, limit):
                return [dict(row(c, 1.0 / (i + 1)), rank=i + 1) for i, c in enumerate(ids)]

        top = HybridRetriever(Branch(), Branch(), priors=priors()).retrieve("Giám đốc?", top_k=2)["results"]
        self.assertEqual([r["chunk_id"] for r in top], ["vbhn-67__dieu-82__k1__0", "vbhn-67__dieu-82__k2__0"])
        bm25 = BM25Retriever.__new__(BM25Retriever)
        bm25._search = Branch()._search
        bm25.priors = priors()
        top = bm25.retrieve("Giám đốc?", top_k=2)["results"]
        self.assertEqual([r["chunk_id"] for r in top], ["vbhn-67__dieu-82__k1__0", "vbhn-67__dieu-82__k2__0"])

    def test_config_builds_filter_from_real_corpus_settings(self):
        rp = RetrievalPriors.from_chunks(corpus(), {"expanded_registry": "data/doanh-nghiep-mo-rong/registry/documents.json",
                                                    "dedup": {"enabled": True, "min_shared_clauses": 3}})
        self.assertTrue(rp.dedup.is_version_pair("luat-59", "vbhn-67"))
        off = RetrievalPriors.from_chunks(corpus(), {"expanded_registry": "data/doanh-nghiep-mo-rong/registry/documents.json",
                                                     "dedup": {"enabled": False}})
        self.assertIsNone(off.dedup)


if __name__ == "__main__":
    unittest.main()
