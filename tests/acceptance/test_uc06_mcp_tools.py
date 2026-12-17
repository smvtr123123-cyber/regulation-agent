"""UC-06 MCP로 도구 제공 — features/mcp_tools.feature 를 실제 MCP 클라이언트로 실행한다.

서버를 stdio 로 띄워 외부 에이전트 앱과 같은 방식으로 부른다 (scripts/mcp_smoke.py 와 같은 연결).
검색 도구는 Ollama 임베딩이 필요해서 이 기능의 시나리오에는 넣지 않았다.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pytest_bdd import given, parsers, scenarios, then, when

from acceptance_helpers import kv_args

ROOT = Path(__file__).resolve().parents[2]
scenarios("mcp_tools.feature")


def _mcp(fn):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "regulation_agent.channels.mcp_server"],
                                       cwd=str(ROOT))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            return await fn(s)
    return asyncio.run(go())


@pytest.fixture
def outcome() -> dict:
    return {}


@given("MCP 클라이언트가 stdio로 regulation-agent 서버에 연결했다")
def _():
    pass  # 각 '만약' 단계가 서버를 띄워 연결한다


@when("도구 목록과 자료 목록을 요청하면")
def _(outcome):
    async def f(s):
        return (await s.list_tools()).tools, (await s.list_resources()).resources
    outcome["tools"], outcome["resources"] = _mcp(f)


@when(parsers.re(r"(?P<args>grade=.+)(?:으로|로) (?:여비 계산 도구를 )?부르면"))
def _(outcome, args):
    a = kv_args(args)
    async def f(s):
        res = await s.call_tool("calculate_travel_expense", a)
        alive = (await s.list_tools()).tools  # 오류 뒤에도 서버가 응답하는지
        return res, bool(alive)
    outcome["res"], outcome["alive"] = _mcp(f)


@when(parsers.parse('"{uri}"를 읽으면'))
def _(outcome, uri):
    async def f(s):
        return (await s.read_resource(uri)).contents[0].text
    outcome["text"] = _mcp(f)


@then(parsers.parse('도구 "{a}"와 "{b}"이 있다'))
def _(outcome, a, b):
    names = {t.name for t in outcome["tools"]}
    assert {a, b} <= names, names


@then("두 도구 모두 읽기 전용(readOnlyHint)이다")
def _(outcome):
    assert all(t.annotations and t.annotations.read_only_hint for t in outcome["tools"])


@then(parsers.parse('자료 "{uri}"가 있다'))
def _(outcome, uri):
    assert uri in {str(r.uri) for r in outcome["resources"]}


@then(parsers.parse('결과에 "{text}"이 있다'))
def _(outcome, text):
    assert not outcome["res"].is_error and text in outcome["res"].content[0].text


@then("오류 응답을 받는다")
def _(outcome):
    assert outcome["res"].is_error


@then("서버는 계속 동작한다")
def _(outcome):
    assert outcome["alive"]


@then("대상 규정 5종 이름이 있다")
def _(outcome):
    for name in ("여비규정", "복무규정", "국외출장", "유연근무", "법인카드"):
        assert name in outcome["text"], outcome["text"][:300]
