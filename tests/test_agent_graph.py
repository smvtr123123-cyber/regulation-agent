"""LangGraph 검사 노드 테스트 (모델 호출 없이 상태만 넣어 확인)."""

from regulation_agent.agent_graph import after_check, after_llm, check

TOOL = {"role": "tool", "content": "출장 구분: 숙박출장\n합계: 430,000원"}


def _state(answer, fixes=0):
    return {"messages": [{"role": "user", "content": "q"}, TOOL, {"role": "assistant", "content": answer}],
            "steps": [], "fixes": fixes}


def test_check_passes_when_total_in_answer():
    s = _state("총 430,000원입니다.")
    assert check(s) == {}


def test_check_asks_rewrite_on_mismatch():
    out = check(_state("총 410,000원입니다."))
    assert out["fixes"] == 1 and "430,000원" in out["messages"][0]["content"]
    assert after_check({"messages": out["messages"]}) == "llm"


def test_check_gives_up_after_one_fix():
    assert check(_state("총 410,000원입니다.", fixes=1)) == {}


def test_routes():
    assert after_llm({"messages": [{"role": "assistant", "tool_calls": [{}]}]}) == "tools"
    assert after_llm({"messages": [{"role": "assistant", "content": "답"}]}) == "check"
