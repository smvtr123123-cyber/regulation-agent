"""LLM에게 보여 주는 도구 목록 (BC-3 · application, ADR-013 도구 계약).

이 JSON 스키마는 학습 데이터와 글자 단위로 같아야 한다 (tests/snapshots/tool_catalog.json 으로 고정).
"""

from ...travel.application.service import GRADES, REGIONS

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculate_travel_expense",
            "description": "국내 출장 여비(일비·식비·숙박비·운임·당일출장비)를 여비규정에 따라 계산한다. 금액 질문에 사용.",
            "parameters": {
                "type": "object",
                "properties": {
                    "grade": {"type": "string", "enum": list(GRADES), "description": "직급"},
                    "round_trip_km": {"type": "number", "description": "근무지 기준 왕복 거리(km). 당일 시외 출장이면 넣기, 모르면 생략"},
                    "same_day": {"type": "boolean", "description": "당일 귀임(숙박 없음) 여부"},
                    "area": {"type": "string", "enum": ["시내", "시외"], "description": "같은 시·군 안(시내 외근)이면 시내, 다른 시·군이면 시외"},
                    "hours": {"type": "number", "description": "당일 출장 시간(시간)"},
                    "days": {"type": "integer", "description": "여행 일수 (예: 2박 3일이면 3)"},
                    "nights": {"type": "integer", "description": "숙박 밤 수 (예: 2박 3일이면 2)"},
                    "region": {"type": "string", "enum": list(REGIONS), "description": "숙박 지역. 서울특별시=서울, 부산·대구·인천·광주·대전·울산=광역시, 그 밖=기타"},
                    "lodging_spent_per_night": {"type": "integer", "description": "실제 1박 숙박비(원), 모르면 생략"},
                    "free_lodging_nights": {"type": "integer", "description": "공단 숙소·친지 집 등 숙박비를 안 쓴 밤 수"},
                    "same_place_long_stay": {"type": "boolean", "description": "한 지역에 15일 넘게 계속 머무는 출장이면 true"},
                    "official_car": {"type": "boolean", "description": "공용차량 이용 여부"},
                    "transport_spent": {"type": "integer", "description": "실제 쓴 교통비(KTX·기차·버스·항공 운임, 원). 질문에 나오면 반드시 넣기"},
                },
                "required": ["grade", "area", "same_day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_regulation",
            "description": "사내 규정(여비규정·복무규정·국외출장 운영지침·유연근무제 지침·법인카드 사용지침)에서 관련 조항 원문을 찾는다.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "찾을 내용 (질문을 그대로 넣어도 됨)"}},
                "required": ["query"],
            },
        },
    },
]
