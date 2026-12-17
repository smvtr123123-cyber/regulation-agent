"""근거 조항을 인용하는 규정 RAG (2주차 실험, BC-5 모델 실험 — 제품 경로 아님).

흐름: 질문 → 조항 검색(bge-m3, 상위 k개) → 검색된 조항만 근거로 베이스 모델이 답변 → 인용 검사

인용 검사(cite check)가 중요한 이유
- 1주차에서 모델이 "국가보건복지부 고시 제2023-12호" 같은 없는 출처를 지어내는 것을 확인했다.
- 그래서 답변이 인용한 조항이 '실제로 넣어 준 조항' 안에 있는지 코드로 확인한다.
  넣어 주지 않은 조항을 인용했다면 지어냈을 가능성이 높다.

사용:
    rag = RegulationRAG()
    r = rag.ask("시내에서 5시간 외근하면 출장비가 얼마야?")
    print(r.answer, r.citations, r.invalid_citations)
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..conversation.adapter.ollama_chat import chat
from ..knowledge.adapter.searcher import Searcher
from ..knowledge.application.service import expand_refs
from ..knowledge.domain.model import Hit, invalid_citations, parse_citations
from ..shared.config import CHAT_MODEL

LLM = CHAT_MODEL

SYSTEM = """당신은 한국산업단지공단 직원의 출장·복무 질문에 답하는 규정 도우미입니다.
규칙:
1. 아래 [규정] 안의 내용만 근거로 한국어로 2~4문장 답하세요. 금액·기간·횟수는 규정의 숫자를 그대로 쓰세요.
2. 답의 마지막 줄에 "근거: [규정명 제N조]" 형식으로 실제로 사용한 조항을 모두 적으세요. 별표는 [규정명 별표N] 으로 적습니다.
   예) 근거: [여비규정 제19조], [여비규정 별표2]
3. [규정]에 답이 없으면 지어내지 말고 "제공된 규정에서 확인할 수 없습니다. 인사·총무 담당 부서에 문의하세요."라고 답하세요."""


@dataclass
class RagResult:
    question: str
    answer: str
    hits: list[Hit]
    citations: list[str] = field(default_factory=list)  # "여비규정:제19조" 형식
    invalid_citations: list[str] = field(default_factory=list)  # 넣어 주지 않은 조항을 인용
    seconds: float = 0.0


class RegulationRAG:
    def __init__(self, k: int = 3, mode: str = "dense", model: str = LLM, expand: bool = True, max_extra: int = 2):
        self.searcher = Searcher.build()
        self.k, self.mode, self.model = k, mode, model
        self.expand, self.max_extra = expand, max_extra

    def expand_refs(self, hits: list[Hit]) -> list[Hit]:
        return expand_refs(self.searcher, hits, self.max_extra)

    def generate(self, user: str) -> str:
        msg = chat(self.model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                   options={"num_ctx": 8192, "num_predict": 400, "temperature": 0})
        return msg["content"].strip()

    def ask(self, question: str, use_context: bool = True) -> RagResult:
        t = time.time()
        hits = self.searcher.search(question, k=self.k, mode=self.mode) if use_context else []
        if use_context and self.expand:
            hits = self.expand_refs(hits)
        if use_context:
            ctx = "\n\n".join(h.text for h in hits)
            user = f"[규정]\n{ctx}\n\n[질문]\n{question}"
        else:
            user = f"[규정]\n(제공된 규정 없음)\n\n[질문]\n{question}"
        answer = self.generate(user)
        cites = parse_citations(answer)
        invalid = invalid_citations(cites, hits)
        return RagResult(question, answer, hits, cites, invalid, time.time() - t)
