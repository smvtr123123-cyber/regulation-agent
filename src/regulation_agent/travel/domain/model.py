"""여비 명세 모델 (BC-1 여비 산정 · domain). 합계는 항목 합으로만 계산한다 (INV-1)."""

from __future__ import annotations

from dataclasses import dataclass, field

from .rates import GRADES, REGIONS, REVISED


@dataclass(frozen=True)
class TripRequest:
    """출장 조건 (값 객체). 만들 때 불변식을 검사하고, 어기면 ValueError를 낸다 (INV-3, INV-4)."""

    grade: str
    round_trip_km: float
    same_day: bool
    same_city: bool = False
    hours: float = 8
    days: int = 1
    nights: int = 0
    region: str = "기타"
    lodging_spent_per_night: int | None = None
    free_lodging_nights: int = 0
    official_car: bool = False
    transport_spent: int = 0
    same_place_long_stay: bool = False
    meal_spent_executive: int = 0

    def __post_init__(self) -> None:
        if self.grade not in GRADES:
            raise ValueError(f"grade는 {GRADES} 중 하나여야 합니다: {self.grade}")
        if self.region not in REGIONS:
            raise ValueError(f"region은 {REGIONS} 중 하나여야 합니다: {self.region}")
        for name in ("round_trip_km", "hours", "transport_spent", "meal_spent_executive", "free_lodging_nights"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name}는 0 이상이어야 합니다: {getattr(self, name)}")
        if self.lodging_spent_per_night is not None and self.lodging_spent_per_night < 0:
            raise ValueError(f"lodging_spent_per_night는 0 이상이어야 합니다: {self.lodging_spent_per_night}")
        if self.days < 1:
            raise ValueError(f"days(여행 일수)는 1 이상이어야 합니다: {self.days}")
        if not 0 <= self.nights <= self.days:
            raise ValueError(f"nights(숙박 밤 수)는 0 이상, 여행 일수({self.days}) 이하여야 합니다: {self.nights}")
        if self.free_lodging_nights > self.nights:
            raise ValueError(f"free_lodging_nights({self.free_lodging_nights})는 숙박 밤 수({self.nights})보다 클 수 없습니다")


@dataclass
class Line:
    item: str
    amount: int
    basis: str
    note: str = ""


@dataclass
class TravelResult:
    trip_type: str
    lines: list[Line] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    revised: str = REVISED  # 어느 개정 기준으로 계산했는지 (ADR-016)

    @property
    def total(self) -> int:
        return sum(ln.amount for ln in self.lines)

    def to_text(self) -> str:
        out = [f"출장 구분: {self.trip_type}"]
        out += [f"- {ln.item}: {ln.amount:,}원 ({ln.basis}){' — ' + ln.note if ln.note else ''}" for ln in self.lines]
        out.append(f"합계: {self.total:,}원")
        out += [f"※ {n}" for n in self.notes]
        return "\n".join(out)
