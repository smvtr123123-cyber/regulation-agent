"""규정 청크 검색: 벡터(bge-m3) · 키워드(BM25) · 혼합(RRF) 세 가지 방식.

- 벡터 검색: 질문과 청크를 bge-m3(Ollama)로 임베딩해 Qdrant(로컬 파일 모드, Docker 불필요)에서 코사인 유사도로 찾는다.
  "휴대폰 요금" ↔ "통신비"처럼 단어가 달라도 뜻이 비슷하면 찾는다.
- 키워드 검색(BM25): 글자가 겹치는 정도로 찾는다. 한국어는 조사가 붙어 단어가 잘 안 맞으므로
  띄어쓰기 단위 + 글자 2개씩 자른 조각(바이그램)을 토큰으로 쓴다. "제13조", "법인카드" 같은 고유 표현에 강하다.
- 혼합(RRF, Reciprocal Rank Fusion): 두 검색 결과의 '순위'를 1/(60+순위)로 점수화해 더한다.
  점수 크기가 다른 두 방식을 섞을 때 가장 흔히 쓰는 간단한 방법이다.

사용:
    s = Searcher.build()          # 처음 한 번 색인 (data/index/ 에 저장)
    s.search("시내 출장비 얼마?", k=3, mode="hybrid")
"""

from __future__ import annotations

import atexit
import json
import re
from dataclasses import dataclass
from pathlib import Path

import requests
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from rank_bm25 import BM25Okapi

ROOT = Path(__file__).resolve().parents[2]
CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"
INDEX_DIR = ROOT / "data" / "index" / "qdrant"
COLLECTION = "regulations"
EMBED_MODEL = "bge-m3"
OLLAMA = "http://127.0.0.1:11434"
RRF_K = 60


def embed(texts: list[str], batch: int = 16) -> list[list[float]]:
    vecs: list[list[float]] = []
    for i in range(0, len(texts), batch):
        r = requests.post(f"{OLLAMA}/api/embed", json={"model": EMBED_MODEL, "input": texts[i : i + batch]}, timeout=600)
        r.raise_for_status()
        vecs += r.json()["embeddings"]
    return vecs


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[가-힣A-Za-z0-9]+", text.lower())
    grams = [w[i : i + 2] for w in words for i in range(len(w) - 1)]
    return words + grams


@dataclass
class Hit:
    id: str
    score: float
    text: str
    doc: str
    article: str
    title: str


class Searcher:
    def __init__(self, chunks: list[dict], client: QdrantClient):
        self.chunks = chunks
        self.by_id = {c["id"]: c for c in chunks}
        self.client = client
        self.bm25 = BM25Okapi([tokenize(c["text"]) for c in chunks])

    @classmethod
    def build(cls, rebuild: bool = False, include_forms: bool = False) -> "Searcher":
        chunks = [json.loads(ln) for ln in CHUNKS.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not include_forms:
            chunks = [c for c in chunks if c["kind"] != "form"]  # 빈 서식은 답의 근거가 되기 어렵다
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        client = QdrantClient(path=str(INDEX_DIR))
        atexit.register(client.close)  # 프로그램 종료 시 파일 잠금을 먼저 풀어 종료 오류를 막는다
        exists = client.collection_exists(COLLECTION)
        if exists and not rebuild and client.count(COLLECTION).count == len(chunks):
            return cls(chunks, client)
        if exists:
            client.delete_collection(COLLECTION)
        vecs = embed([c["text"] for c in chunks])
        client.create_collection(COLLECTION, vectors_config=VectorParams(size=len(vecs[0]), distance=Distance.COSINE))
        client.upsert(COLLECTION, [PointStruct(id=i, vector=v, payload={"cid": c["id"]})
                                   for i, (c, v) in enumerate(zip(chunks, vecs))])
        return cls(chunks, client)

    def _hit(self, cid: str, score: float) -> Hit:
        c = self.by_id[cid]
        return Hit(cid, score, c["text"], c["doc"], c["article"], c["title"])

    def dense(self, query: str, k: int) -> list[Hit]:
        qv = embed([query])[0]
        res = self.client.query_points(COLLECTION, query=qv, limit=k).points
        return [self._hit(p.payload["cid"], p.score) for p in res]

    def keyword(self, query: str, k: int) -> list[Hit]:
        scores = self.bm25.get_scores(tokenize(query))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [self._hit(self.chunks[i]["id"], float(scores[i])) for i in order]

    def hybrid(self, query: str, k: int, pool: int = 20) -> list[Hit]:
        fused: dict[str, float] = {}
        for hits in (self.dense(query, pool), self.keyword(query, pool)):
            for rank, h in enumerate(hits, start=1):
                fused[h.id] = fused.get(h.id, 0.0) + 1.0 / (RRF_K + rank)
        top = sorted(fused.items(), key=lambda x: -x[1])[:k]
        return [self._hit(cid, s) for cid, s in top]

    def search(self, query: str, k: int = 3, mode: str = "hybrid") -> list[Hit]:
        return {"dense": self.dense, "keyword": self.keyword, "hybrid": self.hybrid}[mode](query, k)
