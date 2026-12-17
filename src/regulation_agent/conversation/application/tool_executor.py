"""도구 실행부 = 부패방지 계층(ACL) (BC-3 · application).

LLM이 쓰는 말(area="시내", 거리 생략)을 여비 산정 도메인 값(same_city=True, 기본 거리)으로 바꾼다.
"""

from __future__ import annotations

from ... import bootstrap
from ...travel.application.service import calculate_travel_expense


def run_tool(name: str, args: dict) -> str:
    try:
        if name == "calculate_travel_expense":
            # 4B 모델은 true/false 인자를 자주 헷갈려서, 한국어 선택지(시내/시외)로 받아 코드에서 바꾼다 (ADR-006)
            args = dict(args)
            args["same_city"] = args.pop("area", "시외") == "시내"
            return calculate_travel_expense(**args).to_text()
        if name == "search_regulation":
            return bootstrap.regulation_search().search_text(args["query"])
        return f"알 수 없는 도구: {name}"
    except Exception as e:  # 모델이 잘못된 인자를 넘겨도 루프가 죽지 않게, 오류를 모델에게 알려 다시 시도하게 한다
        return f"도구 실행 오류: {e}"
