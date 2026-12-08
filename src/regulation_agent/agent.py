"""도구를 골라 쓰는 에이전트 — 프레임워크 없이 직접 만든 버전.

에이전트 루프의 전부는 이것이다:
  1. 모델에게 [대화 + 쓸 수 있는 도구 목록(JSON 스키마)]을 보낸다.
  2. 모델이 "이 도구를 이 인자로 불러 달라(tool_calls)"고 하면 → 코드가 실제로 실행하고 결과를 대화에 붙인다.
  3. 모델이 도구 호출 없이 글로 답하면 → 그게 최종 답이다.
  4. 무한 반복을 막기 위해 최대 단계 수를 둔다.

LangGraph 같은 프레임워크는 이 루프를 '그래프(노드·엣지)'로 표현하고, 상태 저장·분기·재시도 등을 얹어 준다.
다음 단계에서 같은 에이전트를 LangGraph로 옮겨 차이를 비교한다.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import requests

from .retrieve import OLLAMA
from .tools.search import search_regulation
from .tools.travel import GRADES, REGIONS, calculate

MODEL = "qwen3:4b-instruct"
MAX_STEPS = 5

SYSTEM = """당신은 한국산업단지공단 직원을 돕는 사내 규정 도우미 에이전트입니다. 안내 범위: 여비·출장, 복무(휴가·근무시간), 국외출장, 유연근무, 법인카드.
- 출장 여비 '금액'을 묻는 질문은 반드시 calculate_travel_expense 도구로 계산하세요. 직접 암산하지 마세요.
- 규정 내용(절차·기한·자격·휴가 등)을 묻는 질문은 search_regulation 도구로 조항을 찾은 뒤, 찾은 조항만 근거로 답하세요.
- "얼마", "출장비", "여비"처럼 금액을 묻는 질문은 규정 검색이 아니라 calculate_travel_expense를 먼저 부르세요.
- 시내(같은 시·군) 외근이면 area="시내", same_day=true로, 거리를 모르면 round_trip_km=20으로 넣으세요.
- 질문에 나온 금액(교통비·숙박비)과 일수는 빠짐없이 인자로 넣으세요. 예: "KTX 왕복 12만원" → transport_spent=120000.
- 지역 구분: 서울특별시=서울, 부산·대구·인천·광주·대전·울산=광역시, 그 밖=기타.
- 직급을 모르면 2급이하로 가정하고, 답변에 가정을 밝히세요.
- 최종 답변은 한국어 2~5문장으로 하고, 마지막 줄에 "근거: [규정명 제N조]" 형식으로 근거를 적으세요.
- 도구 결과에 없는 내용은 지어내지 말고 "확인할 수 없습니다"라고 답하세요.
- 회사 업무·규정과 조금이라도 관련 있으면 먼저 도구를 부르세요. 점심 메뉴·날씨처럼 회사 규정과 전혀 무관한 질문에만 도구 없이 "규정에서 확인할 수 없습니다. 이 도우미는 사내 규정(여비·복무·국외출장·유연근무·법인카드)만 안내합니다."라고 답하세요."""

# 4주차: 파인튜닝한 모델은 긴 규칙 없이 이 짧은 프롬프트로 동작하는 것이 목표다 (학습 데이터도 이 프롬프트로 만든다)
SHORT_SYSTEM = "당신은 한국산업단지공단 사내 규정 도우미입니다. 필요한 도구를 불러 답하고, 마지막 줄에 근거 조항을 밝히세요."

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


def _run_tool(name: str, args: dict) -> str:
    try:
        if name == "calculate_travel_expense":
            # 4B 모델은 true/false 인자를 자주 헷갈려서, 한국어 선택지(시내/시외)로 받아 코드에서 바꾼다
            args = dict(args)
            args["same_city"] = args.pop("area", "시외") == "시내"
            # 거리를 모르면: 시내 20km, 당일 시외 100km(별표3), 숙박출장은 거리와 무관
            args.setdefault("round_trip_km", 20 if args["same_city"] else (100 if args.get("same_day") else 400))
            return calculate(**args).to_text()
        if name == "search_regulation":
            return search_regulation(args["query"])
        return f"알 수 없는 도구: {name}"
    except Exception as e:  # 모델이 잘못된 인자를 넘겨도 루프가 죽지 않게, 오류를 모델에게 알려 다시 시도하게 한다
        return f"도구 실행 오류: {e}"


@dataclass
class Step:
    tool: str
    args: dict
    result: str


@dataclass
class AgentResult:
    question: str
    answer: str
    steps: list[Step] = field(default_factory=list)
    seconds: float = 0.0
    messages: list[dict] = field(default_factory=list)  # 시스템 메시지를 뺀 전체 대화


def run(question: str, model: str = MODEL, verbose: bool = False, system: str = SYSTEM,
        history: list[dict] | None = None) -> AgentResult:
    """history: 앞선 대화(시스템 메시지 제외). 결과의 messages를 다음 질문의 history로 넘기면 이어지는 대화가 된다."""
    t = time.time()
    messages = [{"role": "system", "content": system}, *(history or []), {"role": "user", "content": question}]
    steps: list[Step] = []
    for _ in range(MAX_STEPS):
        r = requests.post(f"{OLLAMA}/api/chat", json={
            "model": model, "messages": messages, "tools": TOOLS, "stream": False, "think": False,
            "options": {"num_ctx": 8192, "temperature": 0},
        }, timeout=600)
        r.raise_for_status()
        msg = r.json()["message"]
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return AgentResult(question, msg.get("content", "").strip(), steps, time.time() - t, messages[1:])
        for call in calls:
            fn = call["function"]
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            result = _run_tool(fn["name"], args)
            steps.append(Step(fn["name"], args, result))
            if verbose:
                print(f"  → 도구 {fn['name']}({json.dumps(args, ensure_ascii=False)})")
            messages.append({"role": "tool", "content": result, "tool_name": fn["name"]})
    return AgentResult(question, "단계 한도를 넘었습니다. 질문을 나눠서 다시 물어봐 주세요.", steps, time.time() - t, messages[1:])
