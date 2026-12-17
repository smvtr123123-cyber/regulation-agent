"""규정 도우미 MCP 서버 (입력 채널, ADR-009) — 여비 계산기와 규정 검색을 다른 AI 앱(Claude Desktop, Claude Code 등)에 공개한다.

MCP(Model Context Protocol)는 'AI 앱 ↔ 도구'를 잇는 표준 규격이다.
지금까지는 우리 에이전트 안에서만 도구를 쓸 수 있었지만, MCP 서버로 감싸면
어떤 모델을 쓰는 앱이든 이 도구를 꽂아 쓸 수 있다. (모델과 도구의 분리)

실행: uv run python -m regulation_agent.mcp_server   (표준입출력 stdio 방식)
주의: stdio 방식에서는 표준출력이 통신 통로라 print()를 쓰면 안 된다.
"""

from __future__ import annotations

import csv
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from .. import bootstrap
from ..shared.config import SOURCES
from ..travel.application import service as travel

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

server = MCPServer(
    name="regulation-agent",
    instructions=(
        "한국산업단지공단 사내 규정(여비·복무·국외출장·유연근무·법인카드) 도우미 도구입니다. "
        "출장 여비 금액은 calculate_travel_expense로 계산하고, 규정 내용은 search_regulation으로 조항을 찾아 "
        "조항명을 근거로 밝혀 답하세요."
    ),
)


@server.tool(annotations=READ_ONLY)
def calculate_travel_expense(
    grade: Annotated[Literal["임원", "1급", "2급이하"], Field(description="직급")],
    area: Annotated[Literal["시내", "시외"], Field(description="같은 시·군 안이면 시내, 다른 시·군이면 시외")],
    same_day: Annotated[bool, Field(description="당일 귀임(숙박 없음)이면 true")],
    round_trip_km: Annotated[
        float | None, Field(description="근무지 기준 왕복 거리(km). 모르면 생략: 시내 20, 당일 시외 100으로 계산")
    ] = None,
    hours: Annotated[float, Field(description="당일 출장 시간")] = 8,
    days: Annotated[int, Field(description="여행 일수 (2박 3일 → 3)")] = 1,
    nights: Annotated[int, Field(description="숙박 밤 수 (2박 3일 → 2)")] = 0,
    region: Annotated[
        Literal["서울", "광역시", "기타"],
        Field(description="숙박 지역. 부산·대구·인천·광주·대전·울산은 광역시"),
    ] = "기타",
    lodging_spent_per_night: Annotated[int | None, Field(description="실제 1박 숙박비(원)")] = None,
    free_lodging_nights: Annotated[int, Field(description="공단 숙소·친지 집 등 숙박비를 안 쓴 밤 수")] = 0,
    official_car: Annotated[bool, Field(description="공용차량 이용 여부")] = False,
    transport_spent: Annotated[int, Field(description="실제 쓴 교통비(원)")] = 0,
) -> str:
    """국내 출장 여비(일비·식비·숙박비·운임·당일출장비)를 여비규정에 따라 계산합니다. 항목마다 근거 조항을 돌려줍니다."""
    return travel.calculate_travel_expense(
        grade=grade, round_trip_km=round_trip_km, same_day=same_day, same_city=(area == "시내"), hours=hours, days=days, nights=nights,
        region=region, lodging_spent_per_night=lodging_spent_per_night, free_lodging_nights=free_lodging_nights,
        official_car=official_car, transport_spent=transport_spent,
    ).to_text()


@server.tool(annotations=READ_ONLY)
def search_regulation(
    query: Annotated[str, Field(description="찾을 내용. 질문을 그대로 넣어도 됩니다")],
    k: Annotated[int, Field(description="가져올 조항 수", ge=1, le=8)] = 3,
) -> str:
    """사내 규정에서 질문과 관련된 조항 원문을 찾습니다 (bge-m3 의미 검색 + 별표 참조 확장)."""
    return bootstrap.regulation_search().search_text(query, k=k)


@server.resource("regulations://sources", name="규정 목록", mime_type="text/markdown")
def sources() -> str:
    """검색 대상 규정 목록과 개정일·출처."""
    with open(SOURCES, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    lines = ["| 규정 | 개정일 | 출처 |", "|---|---|---|"]
    lines += [f"| {r['org']} {r['title']} | {r['revised']} | {r['source']} |" for r in rows]
    return "\n".join(lines) + "\n\n라이선스: " + (rows[0]["license"] if rows else "")


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
