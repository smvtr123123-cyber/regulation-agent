"""추출한 규정 텍스트 파일 → 조항 청크 파일(chunks.jsonl) (BC-4 규정 수집 · adapter).

chunks.jsonl 형식은 규정 지식 BC와의 계약(공표 언어)이다.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from ..domain.chunking import Chunk, chunk_text


def chunk_dir(raw_dir: Path, out_path: Path) -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for txt in sorted(raw_dir.glob("*.txt")):
        doc = txt.stem.replace("_", " ")
        all_chunks += chunk_text(doc, txt.read_text(encoding="utf-8"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    return all_chunks
