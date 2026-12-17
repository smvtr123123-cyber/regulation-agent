"""같은 에이전트를 LangGraph로 다시 만든 버전 — 기준 구현 (BC-3 · application, ADR-007).

그래프 구조:

    START → llm ──(도구 호출 있음)──→ tools → llm …
              └──(도구 호출 없음)──→ check ──(금액 불일치, 1회만)──→ llm
                                        └──(통과)──→ END

직접 구현(for 루프)과 달라지는 점
- 흐름이 '노드와 엣지'로 드러나서, 중간에 검사 노드(check)를 끼우는 것 같은 분기가 쉽다.
- 체크포인터(MemorySaver)가 대화 상태를 thread_id 별로 저장 → "그럼 서울이면?" 같은 이어지는 질문이 된다.
- 단계 한도는 recursion_limit 설정으로 대신한다.
도구·프롬프트·모델 호출은 loop_agent.py 와 같은 것을 써서, 차이가 '구조'에서만 나오게 했다.
"""

from __future__ import annotations

import json
import operator
import time
import uuid
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph

from ... import bootstrap
from ..domain.answer_check import rewrite_request
from ..domain.scope import SYSTEM
from .loop_agent import MODEL, AgentResult, Step
from .tool_catalog import TOOLS
from .tool_executor import run_tool


class State(TypedDict):
    messages: Annotated[list[dict], operator.add]  # 노드가 돌려준 메시지는 기존 목록 뒤에 '더해진다'
    steps: Annotated[list[dict], operator.add]  # 체크포인터가 저장할 수 있게 dict로 보관
    fixes: int


def llm(state: State) -> dict:
    return {"messages": [bootstrap.chat_model()(MODEL, state["messages"], TOOLS)]}


def tools(state: State) -> dict:
    msgs, steps = [], []
    for call in state["messages"][-1].get("tool_calls") or []:
        fn = call["function"]
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            args = json.loads(args)
        result = run_tool(fn["name"], args)
        steps.append({"tool": fn["name"], "args": args, "result": result})
        msgs.append({"role": "tool", "content": result, "tool_name": fn["name"]})
    return {"messages": msgs, "steps": steps}


def check(state: State) -> dict:
    """최종 답의 금액이 계산기 합계와 같은지 검사. 다르면 고쳐 쓰라는 메시지를 붙인다 (규칙: domain.answer_check)."""
    msg = rewrite_request(state["messages"], state["fixes"])
    return {"fixes": state["fixes"] + 1, "messages": [msg]} if msg else {}


def after_llm(state: State) -> str:
    return "tools" if state["messages"][-1].get("tool_calls") else "check"


def after_check(state: State) -> str:
    return "llm" if state["messages"][-1]["role"] == "user" else END


def build():
    g = StateGraph(State)
    g.add_node("llm", llm)
    g.add_node("tools", tools)
    g.add_node("check", check)
    g.add_edge(START, "llm")
    g.add_conditional_edges("llm", after_llm, {"tools": "tools", "check": "check"})
    g.add_edge("tools", "llm")
    g.add_conditional_edges("check", after_check, {"llm": "llm", END: END})
    return g.compile(checkpointer=MemorySaver())


GRAPH = build()


def run(question: str, thread_id: str | None = None, verbose: bool = False) -> AgentResult:
    """thread_id 를 같게 주면 앞선 대화를 기억한다. 없으면 매번 새 대화."""
    t = time.time()
    config = {"configurable": {"thread_id": thread_id or uuid.uuid4().hex}, "recursion_limit": 12}
    prev = GRAPH.get_state(config).values
    first = not prev.get("messages")
    new_msgs = ([{"role": "system", "content": SYSTEM}] if first else []) + [{"role": "user", "content": question}]
    n_steps = len(prev.get("steps", []))
    try:
        out = GRAPH.invoke({"messages": new_msgs, "fixes": 0, **({"steps": []} if first else {})}, config)
    except GraphRecursionError:
        return AgentResult(question, "단계 한도를 넘었습니다. 질문을 나눠서 다시 물어봐 주세요.", [], time.time() - t)
    steps = [Step(**d) for d in out["steps"][n_steps:]]
    if verbose:
        for s in steps:
            print(f"  → 도구 {s.tool}({json.dumps(s.args, ensure_ascii=False)})")
        if out["fixes"]:
            print("  → 검사 노드가 금액 불일치를 잡아 답을 다시 쓰게 함")
    return AgentResult(question, out["messages"][-1].get("content", "").strip(), steps, time.time() - t)


def mermaid() -> str:
    return GRAPH.get_graph().draw_mermaid()
