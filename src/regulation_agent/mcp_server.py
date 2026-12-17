"""호환 진입점: `python -m regulation_agent.mcp_server` (3주차 문서·MCP 등록 명령을 그대로 쓰기 위해 남김).
실제 코드는 channels/mcp_server.py.
"""

from .channels.mcp_server import main, server  # noqa: F401

if __name__ == "__main__":
    main()
