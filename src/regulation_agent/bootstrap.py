"""조립 지점 (composition root). 기술 구현(adapter)을 만들어 유스케이스에 꽂는 유일한 곳.

application 레이어는 adapter를 직접 import하지 않고 여기서 받아 쓴다 (arch-decisions 1.1).
무거운 객체(검색 색인)는 처음 쓸 때 한 번만 만든다.
"""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def regulation_search():
    from .knowledge.adapter.searcher import Searcher
    from .knowledge.application.service import RegulationSearch

    return RegulationSearch(Searcher.build(), mode="dense")


def chat_model():
    from .conversation.adapter.ollama_chat import chat

    return chat
