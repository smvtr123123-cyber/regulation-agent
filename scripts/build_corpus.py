"""받아 둔 규정(HWP)을 텍스트로 바꾸고 조항 단위 청크(data/processed/chunks.jsonl)를 만든다.

실행 순서:
  python scripts/fetch_alio.py      # 1) ALIO에서 규정 받기 + 출처 기록
  python scripts/build_corpus.py    # 2) HWP → 텍스트(표 복원) → 조항 청크
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from regulation_agent.ingestion.adapter.corpus_files import chunk_dir  # noqa: E402
from regulation_agent.ingestion.adapter.hwp import hwp_to_text  # noqa: E402

RAW = ROOT / "data" / "raw" / "alio"
OUT = ROOT / "data" / "processed" / "chunks.jsonl"

for hwp in sorted(RAW.glob("*.hwp")):
    text = hwp_to_text(hwp)
    hwp.with_suffix(".txt").write_text(text, encoding="utf-8")
    print(f"변환: {hwp.stem:28s} {len(text):>7,}자  표 {text.count(chr(10) + '|---'):>2}개")

chunks = chunk_dir(RAW, OUT)
print(f"\n청크 {len(chunks)}개 → {OUT}")
for doc in sorted({c.doc for c in chunks}):
    kinds = Counter(c.kind for c in chunks if c.doc == doc)
    print(f"  {doc:28s} 조항 {kinds['article']:>3}  별표 {kinds['appendix']:>2}  서식 {kinds['form']:>2}")
