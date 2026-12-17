"""도구 계약 고정 (ADR-011, ADR-013).

LLM에게 보여 주는 도구 스키마·시스템 프롬프트와 MCP 도구 스키마가 바뀌면 실패한다.
학습 데이터(data/sft)가 이 문자열 그대로 만들어졌기 때문에, 바꾸려면 먼저
'데이터를 다시 만들고 재학습할지'를 결정한 뒤 스냅샷을 갱신한다:
    uv run python tests/update_snapshots.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from regulation_agent.channels import mcp_server
from regulation_agent.conversation.application.tool_catalog import TOOLS
from regulation_agent.conversation.domain.scope import REFUSAL, SHORT_SYSTEM, SYSTEM

SNAP = Path(__file__).with_name("snapshots")


def load(name: str):
    return json.loads((SNAP / name).read_text(encoding="utf-8"))


def mcp_tools() -> list[dict]:
    tools = asyncio.run(mcp_server.server.list_tools())
    return json.loads(json.dumps([t.model_dump(mode="json") for t in tools], ensure_ascii=False))


def test_tool_catalog_unchanged():
    assert {"tools": TOOLS, "system": SYSTEM, "short_system": SHORT_SYSTEM} == load("tool_catalog.json")


def test_mcp_tools_unchanged():
    assert mcp_tools() == load("mcp_tools.json")


def test_refusal_text_is_in_long_prompt():
    assert REFUSAL in SYSTEM  # 거절 문구는 한 곳(scope.REFUSAL)에서 정의하고 프롬프트도 같은 문장을 쓴다
