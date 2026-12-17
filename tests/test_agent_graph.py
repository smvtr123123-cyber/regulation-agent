"""LangGraph 검사 노드 테스트 (모델 호출 없이 상태만 넣어 확인)."""

from regulation_agent.conversation.application.graph_agent import after_check, after_llm, check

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


# ── 4단계 Wave 3: 금액 검사를 숫자 경계로 비교 (I-09, UC-05-S05) ──
import pytest  # noqa: E402

from regulation_agent.conversation.domain.answer_check import mentions_amount  # noqa: E402


@pytest.mark.parametrize("total, answer", [("0", "출장비는 10,000원입니다."), ("90,000", "총 390,000원입니다.")])
def test_check_rejects_amount_inside_other_amount(total, answer):
    state = {"messages": [{"role": "user", "content": "q"}, {"role": "tool", "content": f"합계: {total}원"},
                          {"role": "assistant", "content": answer}], "fixes": 0}
    assert "[검사]" in check(state)["messages"][0]["content"]


@pytest.mark.parametrize("answer", ["총 390,000원", "총 390000원", "총 39만원", "39만 원입니다"])
def test_mentions_amount_accepts_korean_forms(answer):
    assert mentions_amount(answer, 390_000)


def test_zero_total_accepts_not_paid_wording():
    assert mentions_amount("공용차량 감액으로 여비가 지급되지 않습니다.", 0)
