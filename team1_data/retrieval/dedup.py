"""Khử Khoản trùng nguyên văn giữa các phiên bản của cùng một văn bản trong top-k.

Corpus có cả Luật Doanh nghiệp 59/2020/QH14 và văn bản hợp nhất 67/VBHN-VPQH (858 Khoản trùng nguyên văn),
NĐ 47/2021/NĐ-CP và 7566/VBHN-BKHĐT (76)... Không khử thì cặp bản sao chiếm hai chỗ trong top-k, LLM nhận ít
căn cứ khác nhau hơn (team1_data/docs_1/week12/tasks.md mục 6.1: 3 câu multi_clause chỉ đạt Recall@5 thô 0,5).

Hai chunk là bản sao khi cùng `duplicate_key` (cùng article_id, clause, nội dung giống nhau sau chuẩn hóa NFC,
khoảng trắng, chữ thường), đúng luật mà bộ đánh giá dùng để gộp Khoản tương đương
(team1_data/evaluation/core.py `equivalence`). Chỉ khử giữa hai văn bản trùng ít nhất `min_shared_clauses`
Khoản (là phiên bản của nhau); các câu mẫu như "Chính phủ quy định chi tiết Điều này" trùng ngẫu nhiên giữa hai
luật khác nhau vẫn là hai căn cứ khác nhau, không bị bỏ.

Trong một nhóm bản sao chỉ còn một chunk, đứng ở chỗ của bản hạng cao nhất (sau priors); các bản còn lại bị bỏ để
ứng viên kế tiếp lấp chỗ. Chunk còn lại là bản của văn bản hợp nhất (số hiệu có "VBHN") nếu bản đó có trong danh
sách ứng viên: văn bản hợp nhất đã gồm các lần sửa đổi nên là căn cứ nên trích. BM25 thường cho bản Luật 59 điểm
cao hơn bản VBHN 67 một chút, nên nếu chỉ giữ bản hạng cao thì câu trả lời luôn trích Luật 59.
Ngoại lệ: chunk của văn bản được nêu đích danh trong câu hỏi luôn được giữ (câu so sánh Luật 59 với VBHN 67
cần cả hai). Xem team1_data/docs_1/week13/tasks.md mục 10.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence


def normalize_content(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().lower()


def duplicate_key(chunk: Mapping) -> tuple:
    """Khóa bản sao: (article_id, clause, nội dung chuẩn hóa). Dùng chung với bộ đánh giá."""
    return chunk["article_id"], chunk["clause"], normalize_content(chunk["content"])


def is_consolidated(document_number: str) -> bool:
    """Văn bản hợp nhất có số hiệu dạng "67/VBHN-VPQH", "7566/VBHN-BKHĐT"."""
    return "VBHN" in document_number.upper()


class DuplicateFilter:
    def __init__(self, version_pairs: Iterable[tuple[str, str]], consolidated: Iterable[str] = ()) -> None:
        self.pairs = frozenset(frozenset(p) for p in version_pairs)
        self.consolidated = frozenset(consolidated)  # văn bản hợp nhất: được giữ thay bản sao của văn bản gốc

    @classmethod
    def from_chunks(cls, chunks: Iterable[Mapping], min_shared_clauses: int = 20) -> "DuplicateFilter":
        """Cặp văn bản là phiên bản của nhau khi có ít nhất `min_shared_clauses` Khoản trùng `duplicate_key`."""
        if isinstance(min_shared_clauses, bool) or not isinstance(min_shared_clauses, int) or min_shared_clauses < 1:
            raise ValueError("min_shared_clauses must be a positive integer")
        groups: dict[tuple, set[str]] = {}
        consolidated: set[str] = set()
        for c in chunks:
            groups.setdefault(duplicate_key(c), set()).add(c["document_id"])
            if is_consolidated(c.get("document_number", "")):
                consolidated.add(c["document_id"])
        shared: Counter = Counter()
        for documents in groups.values():
            docs = sorted(documents)
            for i, a in enumerate(docs):
                for b in docs[i + 1:]:
                    shared[(a, b)] += 1
        return cls((p for p, n in shared.items() if n >= min_shared_clauses), consolidated)

    def is_version_pair(self, a: str, b: str) -> bool:
        return frozenset((a, b)) in self.pairs

    def apply(self, rows: Sequence[Mapping], keep_documents: Iterable[str] = ()) -> list[Mapping]:
        """Mỗi nhóm bản sao còn một chunk ở chỗ bản hạng cao nhất, ưu tiên bản hợp nhất; không đánh lại rank.

        Khi bản hợp nhất thay bản gốc, nó nhận điểm của chỗ đó để danh sách vẫn giảm dần theo điểm.
        """
        keep = set(keep_documents)
        kept: list[Mapping] = []
        seen: dict[tuple, list[int]] = {}  # khóa → vị trí trong `kept`
        for row in rows:
            key = duplicate_key(row)
            slots = seen.setdefault(key, [])
            doc = row["document_id"]
            if doc not in keep:
                hit = next((i for i in slots if self.is_version_pair(doc, kept[i]["document_id"])), None)
                if hit is not None:
                    prev = kept[hit]["document_id"]
                    if doc in self.consolidated and prev not in self.consolidated and prev not in keep:
                        kept[hit] = dict(row, score=kept[hit]["score"])
                    continue
            slots.append(len(kept))
            kept.append(row)
        return kept
