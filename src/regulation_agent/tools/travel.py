"""여비 계산기 도구 (한국산업단지공단 여비규정, 2026.11.23 개정 기준).

왜 계산을 LLM에게 맡기지 않고 코드로 하나?
- 2주차에서 4B 모델이 긴 조항 안의 비슷한 숫자(7일/10일, 주 15시간/1일 3시간)를 헷갈렸다.
- 금액 계산은 틀리면 안 되는 일이라, 규칙은 코드로 고정하고 LLM은 "언제 이 도구를 부를지"만 판단하게 한다.
  이것이 에이전트에서 '도구(tool)'를 쓰는 가장 큰 이유다.

모든 금액 항목에 근거 조항을 함께 돌려준다.
규정 개정 시 아래 상수만 고치면 된다 (출처: data/sources.csv 의 여비규정).
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ── 별표 금액 (단위: 원) ──────────────────────────────────────────────
DAILY = {"임원": 30_000, "1급": 25_000, "2급이하": 25_000}  # 별표1 일비
MEAL = {"임원": None, "1급": 25_000, "2급이하": 25_000}  # 별표1 식비 (임원은 실비)
LODGING_CAP = {"서울": 100_000, "광역시": 80_000, "기타": 70_000}  # 별표1 비고3 (1급 이하 상한)
FREE_LODGING = 20_000  # 별표1 비고3①② 공단 숙소·친지 집·공동 숙박 시 1야당
CITY_UNDER_4H, CITY_OVER_4H = 10_000, 20_000  # 별표2 시내출장비
OUT_OF_CITY_DAY = 20_000  # 별표3 시외당일귀임
SPECIAL_DAY = 30_000  # 별표4 특별당일귀임 (일비 및 식비)
OFFICIAL_CAR_CUT = 10_000  # 별표2·3·4 비고: 공용차량 이용 시 1만원 감액
LONG_STAY_DAYS, LONG_STAY_RATE = 15, 0.8  # 제17조: 15일 초과 시 16일째부터 일비·식비 80%

GRADES = tuple(DAILY)
REGIONS = tuple(LODGING_CAP)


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

    @property
    def total(self) -> int:
        return sum(ln.amount for ln in self.lines)

    def to_text(self) -> str:
        out = [f"출장 구분: {self.trip_type}"]
        out += [f"- {ln.item}: {ln.amount:,}원 ({ln.basis}){' — ' + ln.note if ln.note else ''}" for ln in self.lines]
        out.append(f"합계: {self.total:,}원")
        out += [f"※ {n}" for n in self.notes]
        return "\n".join(out)


def classify(round_trip_km: float, same_day: bool, same_city: bool) -> str:
    """제19조에 따라 출장 구분을 정한다."""
    if not same_day:
        return "숙박출장"
    if round_trip_km <= 120:
        return "시내출장" if same_city else "시외당일귀임"
    if round_trip_km <= 240:
        return "특별당일귀임"
    return "당일 국내여비"  # 제19조②: 왕복 240km 초과 당일귀임은 별표1 국내여비를 지급할 수 있다


def calculate(
    grade: str,
    round_trip_km: float,
    same_day: bool,
    same_city: bool = False,
    hours: float = 8,
    days: int = 1,
    nights: int = 0,
    region: str = "기타",
    lodging_spent_per_night: int | None = None,
    free_lodging_nights: int = 0,
    official_car: bool = False,
    transport_spent: int = 0,
    same_place_long_stay: bool = False,
    meal_spent_executive: int = 0,
) -> TravelResult:
    """국내 출장 여비를 계산한다.

    grade: 임원 / 1급 / 2급이하
    round_trip_km: 근무지 기준 왕복 거리
    same_day: 당일 귀임 여부 / same_city: 같은 시·군 안 출장 여부 / hours: 당일 출장 시간
    days, nights: 여행 일수, 숙박 밤 수 (숙박출장)
    region: 숙박 지역 (서울 / 광역시 / 기타)
    lodging_spent_per_night: 실제 숙박비(1박). 없으면 상한액으로 가정
    free_lodging_nights: 공단 숙소·친지 집 등 숙박비를 쓰지 않은 밤 수
    official_car: 공용차량(또는 임차 차량) 이용 여부
    transport_spent: 실제 쓴 운임(철도·버스·항공 등 실비)
    same_place_long_stay: 같은 지역에 계속 체재하는지 (제17조 적용 여부)
    meal_spent_executive: 임원 식비 실비
    """
    if grade not in GRADES:
        raise ValueError(f"grade는 {GRADES} 중 하나여야 합니다: {grade}")
    if region not in REGIONS:
        raise ValueError(f"region은 {REGIONS} 중 하나여야 합니다: {region}")

    trip = classify(round_trip_km, same_day, same_city)
    r = TravelResult(trip)

    if round_trip_km < 12 and same_day:
        r.notes.append("근무지에서 편도 6km 미만이면 제19조의 당일 출장여비 대상이 아닐 수 있습니다. 부서에 확인하세요.")

    if trip in ("시내출장", "시외당일귀임", "특별당일귀임"):
        if trip == "시내출장":
            amt, basis = (CITY_OVER_4H, "여비규정 제19조①, 별표2 (4시간 이상)") if hours >= 4 else (CITY_UNDER_4H, "여비규정 제19조①, 별표2 (4시간 미만)")
        elif trip == "시외당일귀임":
            amt, basis = OUT_OF_CITY_DAY, "여비규정 제19조①, 별표3"
        else:
            amt, basis = SPECIAL_DAY, "여비규정 제19조②, 별표4 (일비 및 식비)"
        r.lines.append(Line(f"{trip} 여비", amt, basis))
        if official_car:
            table = {"시내출장": "별표2", "시외당일귀임": "별표3", "특별당일귀임": "별표4"}[trip]
            r.lines.append(Line("공용차량 이용 감액", -OFFICIAL_CAR_CUT, f"여비규정 {table} 비고"))
        if trip == "특별당일귀임" and transport_spent:
            r.lines.append(Line("교통비", transport_spent, "여비규정 별표4 (실비)"))
        if trip != "특별당일귀임":
            r.notes.append("시내·시외 당일 출장의 통행료는 영수증으로 정산할 수 있습니다 (제19조①).")
        return r

    # ── 별표1 국내여비 (숙박출장 / 왕복 240km 초과 당일) ──
    if trip == "당일 국내여비":
        days, nights = 1, 0
    full_days = min(days, LONG_STAY_DAYS) if same_place_long_stay else days
    long_days = days - full_days

    daily = DAILY[grade] // 2 if official_car else DAILY[grade]
    car_note = "공용차량 이용으로 일비 2분의 1 (별표1 비고6)" if official_car else ""
    r.lines.append(Line(f"일비 {full_days}일 × {daily:,}원", full_days * daily, "여비규정 제16조, 별표1", car_note))
    if long_days:
        amt = int(long_days * daily * LONG_STAY_RATE)
        r.lines.append(Line(f"일비 {long_days}일 × {daily:,}원 × 80%", amt, "여비규정 제17조", "같은 지역 15일 초과 체재"))

    meal = MEAL[grade]
    if meal is None:
        r.lines.append(Line("식비 (임원 실비)", meal_spent_executive, "여비규정 별표1"))
    else:
        r.lines.append(Line(f"식비 {full_days}일 × {meal:,}원", full_days * meal, "여비규정 제16조, 별표1"))
        if long_days:
            r.lines.append(Line(f"식비 {long_days}일 × {meal:,}원 × 80%", int(long_days * meal * LONG_STAY_RATE), "여비규정 제17조"))

    paid_nights = max(nights - free_lodging_nights, 0)
    if paid_nights:
        if grade == "임원":
            spent = lodging_spent_per_night or 0
            r.lines.append(Line(f"숙박비 {paid_nights}박 (임원 실비)", paid_nights * spent, "여비규정 별표1"))
        else:
            cap = LODGING_CAP[region]
            per = cap if lodging_spent_per_night is None else min(lodging_spent_per_night, cap)
            note = "실제 금액을 몰라 상한액으로 가정" if lodging_spent_per_night is None else ""
            if lodging_spent_per_night and lodging_spent_per_night > cap:
                note = f"실제 {lodging_spent_per_night:,}원 중 상한 {cap:,}원까지만 지급"
                r.notes.append(f"부득이하게 상한을 넘었다면 상한의 10분의 3({int(cap * 0.3):,}원)까지 추가 지급을 재신청할 수 있습니다 (별표1 비고4의2).")
            r.lines.append(Line(f"숙박비 {paid_nights}박 × {per:,}원", paid_nights * per, f"여비규정 제16조, 별표1 비고3 ({region} 상한 {cap:,}원)", note))
    if free_lodging_nights:
        r.lines.append(Line(f"숙박비 미지출 {free_lodging_nights}박 × {FREE_LODGING:,}원", free_lodging_nights * FREE_LODGING, "여비규정 별표1 비고3①②"))

    if transport_spent:
        r.lines.append(Line("운임 (실비)", transport_spent, "여비규정 제15조, 별표1"))
    if official_car:
        r.notes.append("공용차량을 이용하면 운임은 지급하지 않습니다 (제8조②).")
    r.notes.append("운임·숙박비는 법인카드로 결제하고, 여행을 마친 다음 날부터 7일 이내에 정산을 요청해야 합니다 (제6조②③).")
    return r
