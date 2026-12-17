"""UC-05 답변 금액 자동 검사 — features/answer_check.feature 를 그대로 실행한다 (모델 호출 없이 그래프 상태만 넣는다)."""

from __future__ import annotations

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from regulation_agent.conversation.application.graph_agent import END, after_check, after_llm, check

scenarios("answer_check.feature")


@pytest.fixture
def state() -> dict:
    return {"messages": [{"role": "user", "content": "출장 여비 얼마야?"}], "steps": [], "fixes": 0}


@pytest.fixture
def outcome() -> dict:
    return {}


@given(parsers.parse('계산기가 "합계: {total}원"을 돌려줬다'))
def _(state, total):
    state["messages"].append({"role": "tool", "content": f"출장 구분: 숙박출장\n합계: {total}원"})


@given(parsers.re(r'LLM 답변(?:에는|에) "(?P<amount>[\d,]+)원"(?:이|만) 있다'))
def _(state, amount):
    state["messages"].append({"role": "assistant", "content": f"여비는 총 {amount}원입니다."})


@given("이미 한 번 다시 쓰기를 요청했다")
def _(state):
    state["messages"].append({"role": "tool", "content": "합계: 224,000원"})
    state["fixes"] = 1


@given("다시 쓴 답변에도 합계가 없다")
def _(state):
    state["messages"].append({"role": "assistant", "content": "여비는 총 214,000원입니다."})


@given("LLM 응답에 tool_calls가 있다")
def _(state):
    state["messages"].append({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "search_regulation"}}]})


@when("검사 노드가 답변을 검사하면")
def _(state, outcome):
    out = check(state)
    outcome["update"] = out
    state["messages"] += out.get("messages", [])


@when("다음 노드를 정하면")
def _(state, outcome):
    outcome["next"] = after_llm(state)


@then("다시 쓰기 요청 없이 끝난다")
@then("더 요청하지 않고 끝난다")
def _(state, outcome):
    assert outcome["update"] == {}
    assert after_check(state) == END


@then(parsers.parse('"{text}" 메시지가 대화에 붙는다'))
def _(state, outcome, text):
    added = outcome["update"].get("messages", [])
    assert added and text in added[-1]["content"], outcome["update"]


@then(parsers.parse("다음 노드는 {node}이다"))
def _(state, outcome, node):
    nxt = outcome.get("next") or after_check(state)
    assert nxt == node
