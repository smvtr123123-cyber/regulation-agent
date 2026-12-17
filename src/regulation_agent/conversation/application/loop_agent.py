"""도구를 골라 쓰는 에이전트 — 프레임워크 없이 직접 만든 버전 (BC-3 · application).

에이전트 루프의 전부는 이것이다:
  1. 모델에게 [대화 + 쓸 수 있는 도구 목록(JSON 스키마)]을 보낸다.
  2. 모델이 "이 도구를 이 인자로 불러 달라(tool_calls)"고 하면 → 코드가 실제로 실행하고 결과를 대화에 붙인다.
  3. 모델이 도구 호출 없이 글로 답하면 → 그게 최종 답이다.
  4. 무한 반복을 막기 위해 최대 단계 수를 둔다.

LangGraph 같은 프레임워크는 이 루프를 '그래프(노드·엣지)'로 표현하고, 상태 저장·분기·재시도 등을 얹어 준다.
다음 단계에서 같은 에이전트를 LangGraph로 옮겨 차이를 비교한다.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from ... import bootstrap
from ...shared.config import CHAT_MODEL
from ..domain.scope import SHORT_SYSTEM, SYSTEM  # noqa: F401  (SHORT_SYSTEM: 평가·데이터 생성에서 함께 씀)
from .tool_catalog import TOOLS
from .tool_executor import run_tool

MODEL = CHAT_MODEL
MAX_STEPS = 5


@dataclass
class Step:
    tool: str
    args: dict
    result: str


@dataclass
class AgentResult:
    question: str
    answer: str
    steps: list[Step] = field(default_factory=list)
    seconds: float = 0.0
    messages: list[dict] = field(default_factory=list)  # 시스템 메시지를 뺀 전체 대화


def run(question: str, model: str = MODEL, verbose: bool = False, system: str = SYSTEM,
        history: list[dict] | None = None) -> AgentResult:
    """history: 앞선 대화(시스템 메시지 제외). 결과의 messages를 다음 질문의 history로 넘기면 이어지는 대화가 된다."""
    t = time.time()
    messages = [{"role": "system", "content": system}, *(history or []), {"role": "user", "content": question}]
    steps: list[Step] = []
    chat = bootstrap.chat_model()
    for _ in range(MAX_STEPS):
        msg = chat(model, messages, TOOLS)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return AgentResult(question, msg.get("content", "").strip(), steps, time.time() - t, messages[1:])
        for call in calls:
            fn = call["function"]
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            result = run_tool(fn["name"], args)
            steps.append(Step(fn["name"], args, result))
            if verbose:
                print(f"  → 도구 {fn['name']}({json.dumps(args, ensure_ascii=False)})")
            messages.append({"role": "tool", "content": result, "tool_name": fn["name"]})
    return AgentResult(question, "단계 한도를 넘었습니다. 질문을 나눠서 다시 물어봐 주세요.", steps, time.time() - t, messages[1:])
