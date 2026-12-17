"""UC-01 출장 여비 계산 — features/travel_expense.feature 를 그대로 실행한다.

결정적 시나리오(S01~S19)는 여비 산정 유스케이스(travel.application.service)를 직접 부른다.
LLM 시나리오(S20~S22)는 평가셋 결과로 판정한다 (conftest, ADR-015).
문장 형식이 조금씩 다른 조건은 정규식으로 받아 출장 조건(trip)에 쌓고, '만약' 단계에서 한 번 계산한다.
"""

from __future__ import annotations

import re

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from regulation_agent.conversation.application.tool_executor import run_tool
from regulation_agent.travel.application import service
from regulation_agent.travel.application.service import calculate_travel_expense

from acceptance_helpers import won

scenarios("travel_expense.feature")

YES = {"예": True, "아니오": False, "true": True, "false": False}
AMOUNT = r"([\d,]+)원"


@pytest.fixture
def trip() -> dict:
    return {"grade": "2급이하", "same_day": False}


@pytest.fixture
def outcome() -> dict:
    return {}


def _result(outcome):
    assert "error" not in outcome, f"계산 오류: {outcome.get('error')}"
    return outcome["result"]


def _line(r, prefix: str):
    found = [ln for ln in r.lines if ln.item.startswith(prefix)]
    assert found, f"'{prefix}' 항목이 없습니다:\n{r.to_text()}"
    return found[0]


# ── 조건: 출장 형태 ───────────────────────────────────────────────
@given(parsers.parse("왕복 {km:g}km, 당일 귀임 {day}, 같은 시·군 {city}인 출장이다"))
def _(trip, km, day, city):
    trip.update(round_trip_km=km, same_day=YES[day], same_city=YES[city])


@given("2급이하 직원의 시내출장이다")
def _(trip):
    trip.update(same_day=True, same_city=True, round_trip_km=20)


@given(parsers.re(r"(?P<grade>\S+) 직원이 왕복 (?P<km>\d+)km(?: 시외 출장을|를) 당일로 다녀왔다"))
def _(trip, grade, km):
    trip.update(grade=grade, round_trip_km=float(km), same_day=True, same_city=False)


@given(parsers.parse("2급이하 직원이 왕복 {km:d}km 시내출장을 {hours:g}시간 다녀왔다"))
def _(trip, km, hours):
    trip.update(round_trip_km=km, same_day=True, same_city=True, hours=hours)


# 숙박출장: "<직급> 직원이 [공용차량으로] <지역>[ 지역][(도시)](로|으로|에) N박 M일 (출장을 간다|출장을 가고 …|출장을 가서 …|계속 체재한다)"
@given(parsers.re(
    r"(?P<grade>임원|1급|2급이하)(?: 직원)?이 (?P<car>공용차량으로 )?(?P<region>서울|광역시|기타)(?: 지역)?(?:\([^)]*\))?(?:로|으로|에) "
    r"(?P<nights>\d+)박 ?(?P<days>\d+)일 (?P<rest>.+)"))
def _(trip, grade, car, region, nights, days, rest):
    nights, days = int(nights), int(days)
    trip.update(grade=grade, region=region, nights=nights, days=days, same_day=False, round_trip_km=400,
                official_car=bool(car))
    if "친척 집" in rest:
        trip["free_lodging_nights"] = 1
    if "모두 공단 연수원" in rest:
        trip["free_lodging_nights"] = nights
    if "계속 체재" in rest:
        trip["same_place_long_stay"] = True
    if m := re.search(r"숙박비가 " + AMOUNT, rest):
        trip["lodging_spent_per_night"] = won(m.group(1))


@given("숙박비는 모르고 KTX 운임은 46,000원이다")
def _(trip):
    trip.update(lodging_spent_per_night=None, transport_spent=46000)


# 금액 조건: 숙박비·운임(교통비)·식비 실비. 문장 형식이 여러 가지라 금액만 골라낸다
def _money(trip, text: str):
    if m := re.search(r"숙박비는 " + AMOUNT, text):
        trip["lodging_spent_per_night"] = won(m.group(1))
    if m := re.search(r"(?:운임은?|교통비|운임) " + AMOUNT, text):
        trip["transport_spent"] = won(m.group(1))
    if m := re.search(r"식비 실비는 " + AMOUNT, text):
        trip["meal_spent_executive"] = won(m.group(1))


@given(parsers.re(r"^(?P<text>(?!.*(?:직원|임원이))(?!교통비 \S+원을 썼고).*\d원.*)$"))
def _(trip, text):
    _money(trip, text)


@given(parsers.re(r"교통비 (?P<spent>\d+)원을 썼고 공용차량 이용은 (?P<car>\S+)이다"))
def _(trip, spent, car):
    trip.update(transport_spent=int(spent), official_car=YES[car])


@given(parsers.parse("출장 시간은 {hours:g}시간이고 공용차량 이용은 {car}이다"))
def _(trip, hours, car):
    trip.update(hours=hours, official_car=YES[car])


@given(parsers.re(r'(?P<field>grade|region)이 "(?P<value>[^"]+)"인 출장이다'))
def _(trip, field, value):
    trip[field] = value


# ── 조건: LLM 이 부른 도구 인자 (도구 실행부 정규화) ──────────────────
@given(parsers.re(r'LLM이 거리 없이 area="(?P<area>\S+)", same_day=(?P<day>\w+)로 계산기를 불렀다'))
def _(trip, area, day):
    trip.clear()
    trip.update(area=area, same_day=YES[day])


@given(parsers.re(r'LLM이 round_trip_km=(?P<km>\d+), area="(?P<area>\S+)", same_day=(?P<day>\w+)로 계산기를 불렀다'))
def _(trip, km, area, day):
    trip.clear()
    trip.update(round_trip_km=int(km), area=area, same_day=YES[day])


# ── 만약 ─────────────────────────────────────────────────────────
@when("여비를 계산하면")
def _(trip, outcome):
    try:
        outcome["result"] = calculate_travel_expense(**trip)
    except ValueError as e:
        outcome["error"] = str(e)


@when("도구 실행부가 인자를 정규화하면")
def _(trip, outcome, monkeypatch):
    seen = {}
    real = service.calculate

    def spy(**kw):
        seen.update(kw)
        return real(**kw)

    monkeypatch.setattr(service, "calculate", spy)
    run_tool("calculate_travel_expense", dict(trip))
    outcome["called"] = seen


# ── 그러면 ───────────────────────────────────────────────────────
@then(parsers.parse('출장 구분은 "{kind}"이다'))
def _(outcome, kind):
    assert _result(outcome).trip_type == kind


@then(parsers.re(r"합계는 (?P<total>[\d,]+)원이다"))
def _(outcome, total):
    r = _result(outcome)
    assert r.total == won(total), r.to_text()


@then("일비 25,000원, 식비 25,000원, 운임 70,000원이 나온다")
def _(outcome):
    r = _result(outcome)
    assert _line(r, "일비").amount == 25000
    assert _line(r, "식비").amount == 25000
    assert _line(r, "운임").amount == 70000


@then(parsers.re(r"숙박비는 1박 (?P<per>[\d,]+)원(?:으로 계산된다|까지만 지급된다)"))
def _(outcome, per):
    r = _result(outcome)
    assert f"× {won(per):,}원" in _line(r, "숙박비").item, r.to_text()


@then("숙박비는 상한 없이 150,000원이다")
def _(outcome):
    assert _line(_result(outcome), "숙박비").amount == 150000


@then(parsers.re(r'"(?P<text>[^"]+)"(?:이라는 표시가 붙는다| 안내가 붙는다| 주의 문구가 붙는다| 항목이 나온다)'))
def _(outcome, text):
    r = _result(outcome)
    assert text in r.to_text(), r.to_text()


@then("일비는 15일 × 25,000원과 5일 × 25,000원 × 80%로 나뉜다")
def _(outcome):
    r = _result(outcome)
    items = [ln.item for ln in r.lines]
    assert "일비 15일 × 25,000원" in items and "일비 5일 × 25,000원 × 80%" in items, items


@then("80% 감액 항목이 없다")
def _(outcome):
    assert not any("80%" in ln.item for ln in _result(outcome).lines)


@then("일비는 2일 × 12,500원이다")
def _(outcome):
    assert _line(_result(outcome), "일비").item == "일비 2일 × 12,500원"


@then("운임 항목이 없다")
def _(outcome):
    assert not any(ln.item.startswith("운임") for ln in _result(outcome).lines)


@then('모든 금액 항목에 "여비규정" 근거가 있다')
def _(outcome):
    assert all("여비규정" in ln.basis for ln in _result(outcome).lines)


@then(parsers.parse('"{field}" 값 오류가 난다'))
def _(outcome, field):
    assert field in outcome.get("error", ""), outcome


@then(parsers.re(r"왕복 거리는 (?P<km>\d+)km(?:로 채워진다| 그대로다)"))
def _(outcome, km):
    assert outcome["called"]["round_trip_km"] == int(km)

# LLM 시나리오(S20~S22)의 단계는 conftest.py 의 공통 단계를 쓴다.
