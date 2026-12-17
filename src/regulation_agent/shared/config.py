"""공통 설정 (ADR-014). 모든 BC가 여기서 주소·모델·경로를 가져간다.

환경 변수로 덮어쓸 수 있다. 예) 파인튜닝 모델로 바꾸기:
    $env:REGAGENT_MODEL = "ko-toolcall-4b"
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
CHUNKS = DATA / "processed" / "chunks.jsonl"
INDEX_DIR = DATA / "index" / "qdrant"
SOURCES = DATA / "sources.csv"

# Windows에서 localhost는 IPv6를 먼저 시도해 요청마다 2초 늦어진다 (ADR-002)
OLLAMA = os.environ.get("REGAGENT_OLLAMA", "http://127.0.0.1:11434")
CHAT_MODEL = os.environ.get("REGAGENT_MODEL", "qwen3:4b-instruct")
EMBED_MODEL = os.environ.get("REGAGENT_EMBED_MODEL", "bge-m3")
