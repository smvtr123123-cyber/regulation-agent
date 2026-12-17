"""2주차 검색 평가: 골든셋(질문 → 정답 조항)으로 검색 방식별 Hit@k, MRR을 잰다.

- Hit@k: 정답 조항(여러 개면 그중 하나)이 상위 k개 안에 들어 있는 질문 비율
- MRR: 정답이 처음 나온 순위의 역수 평균 (1등이면 1, 2등이면 0.5 …). 순위가 높을수록 좋다.

실행:  python bench/retrieval_bench.py
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from regulation_agent.knowledge.adapter.searcher import Searcher  # noqa: E402

GOLD = ROOT / "eval" / "retrieval_v0.jsonl"
RESULTS = Path(__file__).parent / "results"
MODES = ["keyword", "dense", "hybrid"]
K = 5


def main() -> None:
    t0 = time.time()
    s = Searcher.build(rebuild="--rebuild" in sys.argv)
    print(f"색인 준비: 청크 {len(s.chunks)}개, {time.time() - t0:.1f}초\n")
    items = [json.loads(ln) for ln in GOLD.read_text(encoding="utf-8").splitlines() if ln.strip()]

    summary, misses = [], []
    for mode in MODES:
        ranks, secs = [], []
        for it in items:
            t = time.time()
            hits = s.search(it["q"], k=K, mode=mode)
            secs.append(time.time() - t)
            ids = [h.id for h in hits]
            rank = next((i + 1 for i, cid in enumerate(ids) if cid in it["gold"]), None)
            ranks.append(rank)
            if mode == "hybrid" and (rank is None or rank > 3):
                misses.append((it["id"], it["q"], it["gold"], ids[:3]))
        hit = lambda k: sum(1 for r in ranks if r and r <= k) / len(ranks)  # noqa: E731
        mrr = statistics.mean(1 / r if r else 0 for r in ranks)
        summary.append((mode, hit(1), hit(3), hit(5), mrr, statistics.mean(secs) * 1000))

    names = {"keyword": "키워드(BM25)", "dense": "벡터(bge-m3)", "hybrid": "혼합(RRF)"}
    lines = [
        f"골든셋: {GOLD.name} ({len(items)}문항), 청크 {len(s.chunks)}개\n",
        "| 방식 | Hit@1 | Hit@3 | Hit@5 | MRR | 질문당(ms) |",
        "|---|---:|---:|---:|---:|---:|",
    ] + [f"| {names[m]} | {h1:.0%} | {h3:.0%} | {h5:.0%} | {mrr:.2f} | {ms:.0f} |" for m, h1, h3, h5, mrr, ms in summary]
    lines += ["", "### 혼합 검색에서 상위 3개 안에 정답이 없던 질문"]
    lines += [f"- {i} {q} → 정답 {g} / 검색 {top}" for i, q, g, top in misses] or ["- 없음"]
    report = "\n".join(lines)
    print(report)
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"retrieval_{dt.datetime.now():%Y%m%d_%H%M%S}.md"
    out.write_text(report + "\n", encoding="utf-8")
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
