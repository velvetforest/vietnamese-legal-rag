"""Chạy lại 10 câu demo VLRA-82 (top-5 thô) trên corpus gộp, có và không khử Khoản trùng.

    python scripts/demo_dedup_vlra82.py [--config evaluation/retrieval/configs/dedup_2026_12_08.json]
        [--out evaluation/retrieval/runs/dedup-demo-vlra82.json]

Cùng 10 câu và cùng cách tính với team1_data/docs_1/week12/tasks.md mục 6.1: Recall@5 theo nhóm căn cứ
tương đương (`relevant_unit_groups`) trên đúng 5 chunk thô đầu tiên, không gộp trước khi cắt. Mỗi cấu hình trong
file config (BM25/Hybrid, có/không dedup) dựng retriever như `python -m team1_data.evaluation run`. Báo cáo lưu
`raw_results` từng câu; số tổng hợp tính lại từ đó.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qdrant_client import QdrantClient  # noqa: E402

from team1_data.evaluation.core import CHUNKS, _Cache, build_retriever, check_inputs  # noqa: E402
from team1_data.retrieval.common import DEFAULT_LEGAL_STATUS, load_chunks  # noqa: E402

TEST_SET = ROOT / "team1_data/golden/test_set_v1.json"
DEMO_IDS = ("test_001", "test_020", "test_030", "test_045", "test_048", "test_053", "test_056",
            "test_063", "test_070", "test_077")
TOP_K = 5


def recall_at_5(raw: list[dict], groups: list[list[str]]) -> float | None:
    if not groups:
        return None
    ids = {r["chunk_id"] for r in raw[:TOP_K]}
    return sum(bool(ids & set(g)) for g in groups) / len(groups)


def summarize(rows: list[dict]) -> dict:
    by: dict[str, list[float]] = {}
    for r in rows:
        if r["recall_at_5"] is not None:
            by.setdefault(r["complexity"], []).append(r["recall_at_5"])
            by.setdefault("all", []).append(r["recall_at_5"])
    return {k: dict(cases=len(v), recall_at_5=round(sum(v) / len(v), 4)) for k, v in sorted(by.items())}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=ROOT / "evaluation/retrieval/configs/dedup_2026_12_08.json")
    p.add_argument("--out", type=Path, default=ROOT / "evaluation/retrieval/runs/dedup-demo-vlra82.json")
    args = p.parse_args(argv)
    cases = {c["id"]: c for c in json.loads(TEST_SET.read_text(encoding="utf-8"))}
    chunks = [c for c in load_chunks(CHUNKS) if c["legal_status"] in DEFAULT_LEGAL_STATUS]
    cache, client = _Cache(), QdrantClient(":memory:")
    report = dict(created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  inputs=check_inputs(TEST_SET, CHUNKS), top_k=TOP_K, demo_ids=list(DEMO_IDS), configs=[])
    try:
        for cfg in json.loads(args.config.read_text(encoding="utf-8")):
            retriever, setup = build_retriever(cfg, chunks, cache, client)
            retriever.retrieve("Khởi động", top_k=TOP_K)  # nạp model trước khi đo
            rows = []
            for cid in DEMO_IDS:
                case = cases[cid]
                start = time.perf_counter()
                raw = retriever.retrieve(case["question"], top_k=TOP_K)["results"]
                rows.append(dict(id=cid, question=case["question"], complexity=case["complexity"],
                                 gold_chunk_ids=case["gold_chunk_ids"],
                                 relevant_unit_groups=case.get("relevant_unit_groups", []),
                                 elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
                                 recall_at_5=recall_at_5(raw, case.get("relevant_unit_groups", [])),
                                 top5=[r["chunk_id"] for r in raw], raw_results=raw))
            report["configs"].append(dict(config=cfg, summary=summarize(rows), cases=rows))
            print(cfg["name"], json.dumps(summarize(rows), ensure_ascii=False))
    finally:
        client.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
