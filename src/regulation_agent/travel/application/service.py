"""여비 산정 유스케이스 (BC-1 · application). 다른 BC와 채널은 이 모듈만 쓴다."""

from __future__ import annotations

from ..domain.model import Line, TravelResult, TripRequest
from ..domain.rates import GRADES, REGIONS, REVISED
from ..domain.rules import calculate, classify

__all__ = ["GRADES", "REGIONS", "REVISED", "Line", "TravelResult", "TripRequest", "calculate_travel_expense", "classify",
           "default_round_trip_km"]


def default_round_trip_km(same_city: bool, same_day: bool | None) -> int:
    """BR-12: 거리를 모를 때 기본값. 시내 20km, 당일 시외 100km(별표3), 숙박출장은 거리와 무관(400km)."""
    return 20 if same_city else (100 if same_day else 400)


def calculate_travel_expense(*, same_day: bool, same_city: bool = False, round_trip_km: float | None = None,
                             **args) -> TravelResult:
    """여비 계산. 거리를 모르면(None) 기본 거리(BR-12)를 쓴다. 나머지 인자는 domain.rules.calculate 와 같다.
    에이전트 도구 실행부와 MCP 서버가 모두 이 함수를 써서 채널마다 기본값이 달라지지 않게 한다 (I-03)."""
    if round_trip_km is None:
        round_trip_km = default_round_trip_km(same_city, same_day)
    return calculate(round_trip_km=round_trip_km, same_day=same_day, same_city=same_city, **args)
