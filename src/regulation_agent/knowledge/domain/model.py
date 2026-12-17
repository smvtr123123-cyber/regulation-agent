"""규정 지식 모델 (BC-2 · domain): 조항, 인용, 인용 검증."""

from __future__ import annotations

import re
from dataclasses import dataclass

APPENDIX_REF = re.compile(r"별표\s*(\d+)")
HEADER = re.compile(r"^\[(.+?) (제\d+조(?:의\d+)?|별표\d+)", re.M)  # 조항 본문 첫 줄 '[여비규정 제16조(…)]'
CITE = re.compile(r"\[([^\[\]]+?)\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?|별표\s*\d+)\]")


@dataclass
class Hit:
    """검색된 조항. id 형식: '규정명:제N조' / '규정명:별표N' (긴 조항은 '#1' 같은 조각 번호가 붙는다)."""

    id: str
    score: float
    text: str
    doc: str
    article: str
    title: str


def parse_citations(answer: str) -> list[str]:
    """답변의 '[규정명 제N조]' 인용을 '규정명:제N조' 형식으로 뽑는다 (중복 제거, 순서 유지)."""
    out = []
    for doc, art in CITE.findall(answer):
        key = f"{doc.strip()}:{re.sub(r'\s+', '', art)}"
        if key not in out:
            out.append(key)
    return out


def base_id(cid: str) -> str:
    return cid.split("#")[0]  # 긴 조항을 나눈 '제7조#1' → '제7조'


def article_ids(hits: list[Hit]) -> set[str]:
    return {base_id(h.id) for h in hits}


def article_ids_in_text(text: str) -> set[str]:
    """검색 도구가 돌려준 조항 원문(여러 조항을 이어 붙인 글)에서 조항 ID를 뽑는다."""
    return {f"{doc}:{art}" for doc, art in HEADER.findall(text)}


def invalid_citations(citations: list[str], given: set[str] | list[Hit]) -> list[str]:
    """넣어 준 조항에 없는 인용 = 지어냈을 가능성이 높은 인용.
    given: 조항 ID 집합, 또는 검색 결과(Hit) 목록."""
    if not isinstance(given, set):
        given = article_ids(given)
    return [c for c in citations if c not in given]
