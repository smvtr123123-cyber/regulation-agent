"""규정 검색 도구: 2주차에 만든 검색(bge-m3 + 별표 참조 확장)을 에이전트가 부를 수 있게 감싼다."""

from __future__ import annotations

from functools import lru_cache

from ..rag import RegulationRAG


@lru_cache(maxsize=1)
def _rag() -> RegulationRAG:
    return RegulationRAG(k=3, mode="dense", expand=True)


def search_regulation(query: str, k: int = 3) -> str:
    """사내 규정(여비·복무·국외출장·유연근무·법인카드)에서 질문과 관련된 조항 원문을 찾아 돌려준다."""
    rag = _rag()
    hits = rag.expand_refs(rag.searcher.search(query, k=k, mode="dense"))
    return "\n\n".join(h.text for h in hits)
