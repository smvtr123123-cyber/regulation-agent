"""규정 검색 유스케이스 (BC-2 · application): 의미 검색 + 별표 참조 확장 (ADR-004)."""

from __future__ import annotations

from ..domain.model import APPENDIX_REF, Hit
from .ports import ArticleIndex


def expand_refs(index: ArticleIndex, hits: list[Hit], max_extra: int = 2) -> list[Hit]:
    """참조 확장: 검색된 조항이 '별표N'을 언급하면 같은 규정의 별표N을 근거에 추가한다.
    규정은 '금액은 별표2에 따른다'처럼 숫자를 별표로 미루는 경우가 많아서,
    조항만 찾고 별표를 못 찾으면 모델이 금액을 답할 수 없다 (실제로 겪음)."""
    have = {h.id for h in hits}
    extra: list[Hit] = []
    for h in hits:
        if h.article.startswith("별표"):
            continue
        body = h.text.split("\n", 1)[-1]  # 머리말 제외
        for n in dict.fromkeys(APPENDIX_REF.findall(body)):
            cid = f"{h.doc}:별표{n}"
            if cid in index.by_id and cid not in have and len(extra) < max_extra:
                extra.append(index.hit(cid, 0.0))
                have.add(cid)
    return hits + extra


class RegulationSearch:
    def __init__(self, index: ArticleIndex, mode: str = "dense", max_extra: int = 2):
        self.index, self.mode, self.max_extra = index, mode, max_extra

    def search(self, query: str, k: int = 3) -> list[Hit]:
        return expand_refs(self.index, self.index.search(query, k=k, mode=self.mode), self.max_extra)

    def search_text(self, query: str, k: int = 3) -> str:
        """사내 규정(여비·복무·국외출장·유연근무·법인카드)에서 질문과 관련된 조항 원문을 찾아 돌려준다."""
        return "\n\n".join(h.text for h in self.search(query, k))
