"""인수 테스트 공통 설정 (5단계: Gherkin 시나리오 1개 = 테스트 1개).

- features/*.feature 의 시나리오를 pytest-bdd 로 그대로 실행한다.
- 시나리오 태그 @UC-xx-Syy 는 pytest 마커 scenario("UC-xx-Syy") 로 바뀐다 → tests/test_traceability.py 가 빠진 시나리오를 잡는다.
- @llm 시나리오는 모델을 직접 부르지 않고, bench/agent_eval.py 가 남긴 가장 최근 결과(JSON)로 판정한다 (ADR-015).
  기본 실행에서는 건너뛰고, `pytest --llm` (또는 --llm-result 파일) 로 판정한다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, then, when

from acceptance_helpers import kv_args, won
from regulation_agent.conversation.domain.answer_check import mentions_amount
from regulation_agent.conversation.domain.scope import REFUSAL

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_TAG = re.compile(r"^UC-\d+-S\d+$")


def pytest_addoption(parser):
    parser.addoption("--llm", action="store_true", help="LLM 시나리오를 가장 최근 평가 결과로 판정")
    parser.addoption("--llm-result", default="", help="판정에 쓸 평가 결과 JSON (기본: bench/results 의 가장 최근 파일)")


def pytest_bdd_apply_tag(tag, function):
    if SCENARIO_TAG.match(tag):
        pytest.mark.scenario(tag)(function)
    elif tag == "llm":
        pytest.mark.llm(function)
    elif tag == "수동":
        pytest.mark.manual(function)
    return True  # 나머지 태그(@BR-xx, @결정적 …)는 문서용. 마커로 만들지 않는다


def pytest_collection_modifyitems(config, items):
    for item in items:  # JUnit 결과에 시나리오 ID를 남긴다 (건너뛴 테스트 포함) → scripts/make_traceability.py
        m = item.get_closest_marker("scenario")
        if m:
            item.user_properties.append(("scenario", m.args[0]))
    if config.getoption("--llm") or config.getoption("--llm-result"):
        return
    skip = pytest.mark.skip(reason="LLM 시나리오: `pytest --llm` 으로 최근 평가 결과에 대해 판정 (ADR-015)")
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip)


def pytest_runtest_setup(item):
    if "manual" in item.keywords:
        pytest.skip("자동 판정 수단 없음: 평가셋에 해당 문항이 없다 (추적성 표에 '수동'으로 표시)")


# ── LLM 시나리오용: 평가 결과 ─────────────────────────────────────
@pytest.fixture(scope="session")
def eval_result(request) -> dict:
    path = request.config.getoption("--llm-result")
    if not path:
        files = sorted((ROOT / "bench/results").glob("agent_v1_*.json"), key=lambda p: p.stat().st_mtime)
        if not files:
            pytest.fail("평가 결과가 없습니다. 먼저 `uv run python bench/agent_eval.py --prompt short` 를 실행하세요")
        path = files[-1]
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data["path"] = str(path)
    data["by_id"] = {it["id"]: it for it in data["items"]}
    data["by_q"] = {it["q"]: it for it in data["items"]}
    return data


@pytest.fixture(scope="session")
def eval_set() -> dict:
    rows = [json.loads(x) for x in (ROOT / "eval/agent_v1.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return {r["id"]: r for r in rows}


# ── LLM 시나리오 공통 단계 ─────────────────────────────────────────
# 질문 문장으로 평가셋 문항을 찾고, 그 문항의 최근 평가 결과(답·도구 호출)를 판정한다.
CALC, SEARCH = "calculate_travel_expense", "search_regulation"


def _ask(eval_result, q):
    assert q in eval_result["by_q"], f"평가셋에 없는 질문: {q}"
    return [eval_result["by_q"][q]]


@given(parsers.re(r'직원이 "(?P<q>[^"]+)"(?:이)?라고 묻는다'), target_fixture="items")
def _given_question(eval_result, q):
    return _ask(eval_result, q)


@when(parsers.re(r'직원이 "(?P<q>[^"]+)"(?:이)?라고 물으면'), target_fixture="items")
def _when_question(eval_result, q):
    return _ask(eval_result, q)


@given(parsers.re(r"평가셋 (?:eval/agent_v1.jsonl의 금액 질문 )?V(?P<a>\d+)~V(?P<b>\d+)이다"), target_fixture="items")
def _given_range(eval_result, a, b):
    return [eval_result["by_id"][f"V{i:02d}"] for i in range(int(a), int(b) + 1)]


@given("같은 대화(thread)에서 여비 계산을 한 번 했다")
@given(parsers.re(r"직전 계산은 .+이었다"))
def _given_history():
    pass  # 평가셋 문항의 history 로 이미 재현돼 있다 (bench/agent_eval.py)


@when("에이전트가 답하면")
@when("에이전트가 각 질문에 답하면")
@when("에이전트가 각 후속 질문에 답하면")
def _when_answer():
    pass  # bench/agent_eval.py 가 이미 답한 결과를 판정한다


def _rate(items, key):
    xs = [bool(it[key]) for it in items]
    return sum(xs) / len(xs)


def _last_calc(item):
    calls = [c for c in item["calls"] if c["tool"] == CALC]
    assert calls, f"계산기를 부르지 않았다 (부른 도구: {[c['tool'] for c in item['calls']] or '없음'})"
    return calls[-1]["args"]


@then(parsers.re(r"(?:계산기 )?인자(?:가 정답 인자와)? 일치(?:하는)? 비율이 (?P<pct>\d+)% 이상이다"))
def _then_arg_rate(items, pct):
    assert _rate(items, "arg") >= int(pct) / 100, f"인자 일치 {_rate(items, 'arg'):.0%} < {pct}%"


@then(parsers.re(r"답변 금액이 정답 합계와 일치하는 비율이 (?P<pct>\d+)% 이상이다"))
def _then_amount_rate(items, pct):
    assert _rate(items, "ans") >= int(pct) / 100, f"금액 일치 {_rate(items, 'ans'):.0%} < {pct}%"


@then(parsers.re(r"답변에 정답 조항이 포함된 비율이 (?P<pct>\d+)% 이상이다"))
def _then_cite_rate(items, pct):
    assert _rate(items, "ans") >= int(pct) / 100, f"정답 조항 포함 {_rate(items, 'ans'):.0%} < {pct}%"


@then("범위 안 질문을 거절한 비율은 0%이다")
def _then_no_over_refusal(items):
    refused = [it["id"] for it in items if "확인할 수 없" in it["answer"]]
    assert not refused, f"범위 안 질문을 거절: {refused}"


@then(parsers.re(r"계산기를 (?P<args>[a-z_]+=.+?)(?:으로|로) (?:다시 )?부른다"))
def _then_calc_args(items, args):
    got = {"grade": "2급이하", **_last_calc(items[0])}
    for k, v in kv_args(args).items():
        assert got.get(k) == v, f"{k}: 기대 {v}, 실제 {got.get(k)} — {got}"


@then(parsers.re(r"나머지 인자\(.+\)는 직전과 같다"))
def _then_rest_args(items):
    assert items[0]["arg"], f"정답 인자와 다름: {_last_calc(items[0])}"


@then(parsers.re(r"답변(?: 합계는|에) (?P<amount>[\d,]+)원(?:이다|이 있다)"))
def _then_amount(items, amount):
    assert mentions_amount(items[0]["answer"], won(amount)), f"답변에 {amount}원 없음: {items[0]['answer'][:60]}"


@then(parsers.re(r'답변에서 "(?P<text>[^"]+)" 가정 문구가 빠진다'))
def _then_no_assumption(items, text):
    assert text not in items[0]["answer"], items[0]["answer"]


@then(parsers.parse("첫 도구 호출은 {tool}이다"))
def _then_first_tool(items, tool):
    assert items[0]["calls"] and items[0]["calls"][0]["tool"] == tool, items[0]["calls"]


@then(parsers.parse("{tool}을 부른다"))
def _then_tool_called(items, tool):
    used = [c["tool"] for c in items[0]["calls"]]
    assert tool in used, f"{tool}을 부르지 않았다 (부른 도구: {used or '없음'})"


@then("도구를 부르지 않는다")
def _then_no_tool(items):
    assert not items[0]["calls"], f"도구를 불렀다: {[c['tool'] for c in items[0]['calls']]}"


@then(parsers.parse('답변에 "{text}"가 있다'))
def _then_text(items, text):
    assert text in items[0]["answer"], f"답변에 {text} 없음: {items[0]['answer'][:60]}"


@then(parsers.parse('답변은 "{text}"로 시작한다'))
def _then_starts(items, text):
    assert items[0]["answer"].strip().startswith(text), f"거절 문구로 시작하지 않음: {items[0]['answer'][:50]}"


@then(parsers.parse('답변에 안내 범위 "{scope}"가 있다'))
def _then_scope(items, scope):
    missing = [w for w in scope.split("·") if w not in items[0]["answer"]]
    assert not missing, f"빠진 안내 범위 {missing}: {items[0]['answer']}"


@then("거절 문구로 답하지 않는다")
def _then_not_refused(items):
    assert REFUSAL[:12] not in items[0]["answer"], items[0]["answer"]


@given("검색 결과에 질문의 답이 없다")
@then(parsers.re(r'"확인할 수 없습니다"라고 답한다'))
def _manual():
    pytest.skip("자동 판정 수단 없음")
