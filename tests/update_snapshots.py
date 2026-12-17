"""도구 계약 스냅샷 갱신. 학습 데이터를 다시 만들기로 결정한 뒤에만 실행한다 (tests/test_contracts.py 참고)."""

import json
from pathlib import Path

from test_contracts import SNAP, mcp_tools

from regulation_agent.conversation.application.tool_catalog import TOOLS
from regulation_agent.conversation.domain.scope import SHORT_SYSTEM, SYSTEM


def dump(name: str, obj) -> None:
    (SNAP / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    print("갱신:", Path(SNAP / name))


if __name__ == "__main__":
    dump("tool_catalog.json", {"tools": TOOLS, "system": SYSTEM, "short_system": SHORT_SYSTEM})
    dump("mcp_tools.json", mcp_tools())
