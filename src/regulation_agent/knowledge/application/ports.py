"""규정 지식이 바깥(색인 기술)에 요구하는 것 (BC-2 · application 포트)."""

from __future__ import annotations

from typing import Protocol

from ..domain.model import Hit


class ArticleIndex(Protocol):
    by_id: dict[str, dict]

    def search(self, query: str, k: int = 3, mode: str = "hybrid") -> list[Hit]: ...

    def hit(self, cid: str, score: float) -> Hit: ...
