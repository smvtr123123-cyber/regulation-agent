"""MCP 서버 접속 시험: 실제 AI 앱처럼 서버를 띄워 도구 목록을 받고 도구를 불러 본다.

사용: uv run python scripts/mcp_smoke.py
"""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "regulation_agent.channels.mcp_server"], cwd=str(ROOT))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        info = await s.initialize()
        print("서버:", info.server_info.name, "| 안내:", (info.instructions or "")[:40], "…")
        for t in (await s.list_tools()).tools:
            print(f"도구: {t.name} — 인자 {list(t.input_schema['properties'])}")
        for r in (await s.list_resources()).resources:
            print(f"자료: {r.uri} ({r.name})")

        res = await s.call_tool("calculate_travel_expense", {
            "grade": "2급이하", "area": "시외", "round_trip_km": 650, "same_day": False,
            "days": 3, "nights": 2, "region": "광역시", "lodging_spent_per_night": 90000, "transport_spent": 120000})
        print("\n[계산기 호출]\n" + res.content[0].text)

        res = await s.call_tool("search_regulation", {"query": "법인카드 영수증 제출 기한", "k": 1})
        print("\n[검색 호출]\n" + res.content[0].text[:300], "…")

        res = await s.call_tool("calculate_travel_expense", {"grade": "사원", "area": "시내", "round_trip_km": 10, "same_day": True})
        print("\n[잘못된 인자]", "오류로 거절됨" if res.is_error else "통과(문제)", "—", res.content[0].text[:80])

        text = (await s.read_resource("regulations://sources")).contents[0].text
        print("\n[규정 목록]\n" + text[:400])


asyncio.run(main())
