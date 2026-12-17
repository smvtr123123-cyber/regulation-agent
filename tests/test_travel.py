"""여비 계산기 테스트. 기대값은 규정 원문(별표1~4, 제17조)을 보고 손으로 계산한 값이다."""

import pytest

from regulation_agent.travel.domain.rules import calculate, classify


@pytest.mark.parametrize("km,same_day,same_city,expected", [
    (30, True, True, "시내출장"),
    (100, True, False, "시외당일귀임"),
    (200, True, False, "특별당일귀임"),
    (300, True, False, "당일 국내여비"),
    (300, False, False, "숙박출장"),
])
def test_classify(km, same_day, same_city, expected):
    assert classify(km, same_day, same_city) == expected


def test_city_trip_over_4h():  # 별표2: 4시간 이상 20,000원
    assert calculate("2급이하", 30, True, same_city=True, hours=5).total == 20_000


def test_city_trip_under_4h_official_car():  # 별표2: 4시간 미만 10,000원, 공용차량 -10,000원
    assert calculate("2급이하", 30, True, same_city=True, hours=3, official_car=True).total == 0


def test_special_day_trip_with_transport():  # 별표4: 30,000원 + 교통비 실비
    r = calculate("1급", 200, True, transport_spent=45_000)
    assert r.trip_type == "특별당일귀임"
    assert r.total == 75_000


def test_overnight_seoul_2nights():
    # 3일 2박 서울, 2급이하, 숙박비 실제 120,000원/박(상한 100,000원), KTX 왕복 110,000원
    # 일비 3×25,000 + 식비 3×25,000 + 숙박 2×100,000 + 운임 110,000 = 460,000
    r = calculate("2급이하", 650, False, days=3, nights=2, region="서울",
                  lodging_spent_per_night=120_000, transport_spent=110_000)
    assert r.total == 460_000
    assert any("10분의 3" in n for n in r.notes)


def test_official_car_halves_daily_allowance():  # 별표1 비고6: 일비 2분의 1
    r = calculate("2급이하", 400, False, days=2, nights=1, region="기타", lodging_spent_per_night=60_000, official_car=True)
    # 일비 2×12,500 + 식비 2×25,000 + 숙박 60,000 = 135,000
    assert r.total == 135_000


def test_long_stay_80_percent():  # 제17조: 15일 초과 시 16일째부터 일비·식비 80%
    r = calculate("2급이하", 500, False, days=20, nights=19, region="기타", lodging_spent_per_night=70_000,
                  same_place_long_stay=True)
    # 일비 15×25,000 + 5×25,000×0.8 + 식비 동일 + 숙박 19×70,000
    expected = 15 * 25_000 + int(5 * 25_000 * 0.8) + 15 * 25_000 + int(5 * 25_000 * 0.8) + 19 * 70_000
    assert r.total == expected


def test_free_lodging_nights():  # 별표1 비고3①: 친지 집 숙박 1야당 20,000원
    r = calculate("1급", 400, False, days=2, nights=1, free_lodging_nights=1)
    assert r.total == 2 * 25_000 + 2 * 25_000 + 20_000


def test_executive_daily_allowance():  # 별표1: 임원 일비 30,000원, 식비·숙박 실비
    r = calculate("임원", 400, False, days=2, nights=1, lodging_spent_per_night=150_000, meal_spent_executive=40_000)
    assert r.total == 2 * 30_000 + 40_000 + 150_000


def test_every_line_has_basis():
    r = calculate("2급이하", 650, False, days=3, nights=2, region="광역시", transport_spent=50_000)
    assert all("여비규정" in ln.basis for ln in r.lines)


def test_invalid_grade():
    with pytest.raises(ValueError):
        calculate("사원", 100, True)


# ── 4단계 Wave 1: 역공학 중 발견한 버그 수정 ──────────────────────
def test_official_car_overnight_pays_no_transport():  # I-01, BR-05: 공용차량 숙박출장은 운임 미지급
    r = calculate("2급이하", 400, False, days=2, nights=1, region="광역시", lodging_spent_per_night=80000,
                  official_car=True, transport_spent=30000)
    assert r.total == 155_000
    assert not any("운임" in ln.item for ln in r.lines)
    assert "30,000원은 공용차량 이용으로 지급 대상이 아닙니다" in r.to_text()


@pytest.mark.parametrize("kwargs, field", [
    ({"days": 1, "nights": 3}, "nights"),                        # I-05: 1일 3박
    ({"days": 2, "nights": 1, "free_lodging_nights": 3}, "free_lodging_nights"),  # 미지출 박 > 숙박 박
    ({"days": 0}, "days"),
    ({"days": 2, "nights": 1, "transport_spent": -1}, "transport_spent"),
])
def test_trip_request_invariants(kwargs, field):  # INV-4
    with pytest.raises(ValueError, match=field):
        calculate("2급이하", 400, False, **kwargs)


def test_result_carries_rate_revision():  # ADR-016
    assert calculate("2급이하", 20, True, True, hours=2).revised == "2026.11.23"
