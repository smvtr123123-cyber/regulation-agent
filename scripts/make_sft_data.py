"""4주차 학습 데이터 생성 ① — 여비 계산·이어지는 질문·범위 밖 거절 (규칙 기반, 정답 보장).

왜 자동으로 만들 수 있나?
- 질문을 '정답 인자'에서 거꾸로 만든다: 먼저 출장 조건(직급·도시·일수·금액)을 뽑고, 그 조건을 여러 말투의 문장으로 바꾼다.
- 도구 결과는 실제 계산기가 만들고, 최종 답도 계산기 결과로 만들기 때문에 숫자가 틀릴 수 없다.
- 학습 목표는 '지식'이 아니라 '행동'이다: 금액 질문 → 계산기, 질문 속 숫자 → 빠짐없이 인자, 답 → 도구 결과에 충실 + 근거.

출력: data/sft/calc.jsonl (한 줄 = 한 대화, messages + tools)
사용: uv run python scripts/make_sft_data.py [--seed 7]
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from regulation_agent.conversation.application.tool_catalog import TOOLS
from regulation_agent.conversation.application.tool_executor import run_tool
from regulation_agent.conversation.domain.scope import ASK_CONTEXT, REFUSAL, SHORT_SYSTEM

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/sft"
CALC = "calculate_travel_expense"

# v1이 광역시로 잘못 분류한 도시(창원 V09, 포항 V18)처럼 큰 '기타' 도시를 더 자주 뽑는다
TRICKY = ["창원", "포항", "수원", "청주", "전주", "천안", "김해", "구미", "제주", "원주"]
CITIES = {
    "서울": "서울",
    **{c: "광역시" for c in ["부산", "대구", "인천", "광주", "대전", "울산"]},
    **{c: "기타" for c in ["수원", "창원", "청주", "전주", "포항", "강릉", "여수", "목포", "원주", "천안",
                          "구미", "진주", "제주", "춘천", "안동", "경주", "군산", "김해", "익산", "충주"]},
}
GRADES = {"1급": "1급", **{g: "2급이하" for g in ["2급", "3급", "4급", "5급", "6급"]}}
TRANSPORT = ["KTX", "SRT", "기차", "고속버스", "시외버스", "비행기", "항공권", "열차"]
LODGE = ["호텔", "숙소", "모텔", "숙박", "비즈니스호텔", "게스트하우스"]
FREE_LODGE = ["친구 집에서", "본가에서", "공단 숙소에서", "공단 연수원에서", "친척 집에서", "지인 집에서"]
CAR = ["공용차", "회사 차", "공용차량", "관용차", "업무용 차량"]
ASK = ["얼마야?", "여비 얼마 받아?", "총 얼마 나와요?", "계산해줘.", "얼마 받을 수 있어?", "출장비 총액 알려줘.",
       "정산하면 얼마예요?", "여비 계산 부탁해요.", "합계가 얼마야?", "받을 금액이 궁금해요."]

OFF_TOPIC = [
    "주말에 볼 만한 영화 추천해줘", "제주도 여행 코스 짜줘", "이 문장 영어로 번역해줘: 회의가 연기되었습니다",
    "2의 10제곱은 얼마야?", "여자친구 생일 선물 뭐가 좋을까?", "김치찌개 레시피 알려줘", "요즘 재밌는 게임 뭐 있어?",
    "아파트 청약은 어떻게 해?", "비트코인 지금 사도 돼?", "자기소개서 첫 문장 써줘", "우주에서 제일 큰 별은?",
    "엑셀에서 VLOOKUP 쓰는 법", "고양이 이름 지어줘", "노트북 뭐 살까?", "올해 프로야구 우승팀 예상해줘",
    "시 한 편 써줘", "자동차 보험 어디가 싸?", "스마트폰 배터리 오래 쓰는 법", "캠핑 장비 추천",
    "세계에서 제일 높은 산은?", "라면 맛있게 끓이는 법", "강아지 이름 지어줘", "넷플릭스 드라마 추천", "연말정산 환급 많이 받는 법",
    "자바스크립트 비동기 설명해줘", "로또 번호 뽑아줘", "기차 시간표 알려줘", "가까운 맛집 어디야?", "와인 추천해줘",
    "명언 하나 알려줘", "중고차 시세 알려줘", "보드게임 추천해줘", "삼행시 지어줘", "부모님 선물 추천", "토익 공부법",
]
OFF_SUFFIX = ["", " 좀", " 부탁해", "요", "?"]

PARTICLE = re.compile(r"(제\d+조(?:의\d+)?|별표\d+)")


def won(n: int) -> str:
    """금액을 여러 말투로: 54000 → 5만 4천원 / 54,000원 / 5만4천원 / 54000원"""
    man, rest = divmod(n, 10_000)
    cheon = rest // 1000
    kor = f"{man}만" + (f" {cheon}천" if cheon else "") + "원" if man else f"{cheon}천원"
    return random.choice([kor, kor.replace(" ", ""), f"{n:,}원", f"{n}원" if random.random() < 0.3 else kor])


def ro(word: str) -> str:
    """받침 있으면 '으로', 없으면 '로'"""
    code = ord(word[-1]) - 0xAC00
    return word + ("으로" if 0 <= code <= 11171 and code % 28 not in (0, 8) else "로")


def citations(result_text: str) -> str:
    refs = []
    for line in result_text.splitlines():
        if "여비규정" not in line:
            continue
        for m in PARTICLE.findall(line):
            ref = f"[여비규정 {m}]"
            if ref not in refs:
                refs.append(ref)
    return "근거: " + ", ".join(refs or ["[여비규정 제16조]"])


def explain(result_text: str, assumptions: list[str]) -> str:
    """계산기 결과 → 최종 답. 숫자는 결과 텍스트에서만 가져온다."""
    lines = result_text.splitlines()
    kind = lines[0].split(": ", 1)[1]
    total = next(ln for ln in lines if ln.startswith("합계")).split(": ", 1)[1]
    items = [re.sub(r" \((?:여비규정|별표)[^)]*\)+", "", ln) for ln in lines if ln.startswith("- ")]
    notes = [ln[2:] for ln in lines if ln.startswith("※ ")][:2]
    out = [f"{ro(kind)} 계산하면 여비는 총 {total}입니다.", *items]
    out += [f"※ {n}" for n in notes]
    if assumptions:
        out.append("(가정: " + " ".join(assumptions) + ")")
    out.append(citations(result_text))
    return "\n".join(out)


# ── 시나리오 뽑기: (질문 조각들, 정답 인자, 가정 문구) ───────────────────────────────
def grade_part(args: dict, assumptions: list[str], allow_none: bool = True) -> str | None:
    if allow_none and random.random() < 0.35:
        assumptions.append("직급을 말씀하지 않아 2급이하 기준으로 계산했습니다.")
        args["grade"] = "2급이하"
        return None
    g = random.choice(list(GRADES) + ["2급", "3급", "4급"])
    args["grade"] = GRADES[g]
    return random.choice([f"{g}이고", f"{g} 직원인데", f"저는 {g}인데", f"직급은 {g}", f"{g}이야", f"{g} 기준으로"])


def overnight(long_stay: bool = False) -> tuple[list[str], dict, list[str]]:
    a: list[str] = []
    city = random.choice(TRICKY) if random.random() < 0.35 else random.choice(list(CITIES))
    if long_stay:
        days = random.randint(16, 40)
    else:
        days = random.choices([2, 3, 4, 5, 6], [40, 30, 15, 10, 5])[0]
    nights = days - 1
    args = {"area": "시외", "same_day": False, "days": days, "nights": nights, "region": CITIES[city]}
    parts = []
    g = grade_part(args, a)
    trip = random.choice([f"{nights}박 {days}일", f"{nights}박{days}일", f"{days}일 일정({nights}박)"])
    if nights == 1 and random.random() < 0.3:
        trip = "하룻밤 자고 오는"
    if long_stay:
        args["same_place_long_stay"] = True
        trip = random.choice([f"{days}일 동안 파견", f"{days}일간 계속 머무는", f"{days}일짜리 장기", f"사업장에 {days}일 동안 파견",
                              f"현장에 {days}일 동안 상주하는", f"한 곳에서 {days}일 머무는"]) + random.choice([f"({nights}박)", f" {nights}박"])
    parts.append(f"{city} {trip} 출장" + random.choice(["", "이야", "이에요", " 가", "을 다녀왔어"]))
    if g:
        parts.insert(random.randint(0, 1), g)

    car = random.random() < 0.25   # v1: 공용차 + 숙박비 조합에서 숙박비 인자를 빠뜨림 (V20)
    if car:
        args["official_car"] = True
        parts.append(f"{random.choice(CAR)} 타고 가")
    r = random.random()
    if r < 0.12:  # 숙박비 안 씀
        free = nights if random.random() < 0.6 else random.randint(1, nights)
        args["free_lodging_nights"] = free
        parts.append(f"{random.choice(FREE_LODGE)} 잤어" if free == nights else f"{free}박은 {random.choice(FREE_LODGE)} 잤고")
        if free < nights:
            lodge = random.randrange(40_000, 150_001, 5_000)
            args["lodging_spent_per_night"] = lodge
            parts.append(f"나머지는 {random.choice(LODGE)} 1박 {won(lodge)}")
    elif r < 0.30:  # 숙박비 모름
        a.append("숙박비를 몰라 지역 상한액으로 계산했습니다.")
        parts.append(random.choice(["숙박비는 아직 몰라", "숙소는 아직 안 정했어", "숙박비 영수증은 아직 없어"]))
    else:
        lodge = random.randrange(40_000, 160_001, random.choice([1_000, 5_000, 10_000]))
        args["lodging_spent_per_night"] = lodge
        parts.append(random.choice([f"{random.choice(LODGE)} 1박 {won(lodge)}", f"{random.choice(LODGE)}는 하룻밤 {won(lodge)}",
                                    f"숙박비 1박에 {won(lodge)}", f"{random.choice(LODGE)} {won(lodge)}짜리"]))
    if not car and random.random() < 0.85:
        fare = random.randrange(20_000, 260_001, random.choice([1_000, 2_000, 10_000]))
        args["transport_spent"] = fare
        parts.append(random.choice([f"{random.choice(TRANSPORT)} 왕복 {won(fare)}", f"교통비 {won(fare)}",
                                    f"{random.choice(TRANSPORT)}비 {won(fare)} 들었어", f"왕복 {random.choice(TRANSPORT)} {won(fare)}"]))
    return parts, args, a


def city_trip() -> tuple[list[str], dict, list[str]]:
    a: list[str] = []
    h = random.choice([1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8])
    args = {"area": "시내", "same_day": True, "hours": h}
    where = random.choice(["시내 외근", "관내 출장", "같은 시 안에서 외근", "근처 고객사 방문", "시청 방문 업무",
                           "같은 구 거래처 미팅", "시내 현장 확인", "구청에 서류 제출하러 외출"])
    hh = f"{h:g}시간"
    parts = [random.choice([f"{where} {hh}", f"{hh} 동안 {where}", f"{where}을 {hh} 했어"])]
    g = grade_part(args, a)
    if g and random.random() < 0.5:
        parts.insert(0, g)
    elif not g:
        a.clear()  # 시내·시외 당일 출장 금액은 직급과 무관 → 가정 문구 불필요
    if random.random() < 0.3:
        args["official_car"] = True
        parts.append(f"{random.choice(CAR)} 이용")
    return parts, args, a


def day_trip(with_km: bool = True) -> tuple[list[str], dict, list[str]]:
    a: list[str] = []
    args: dict = {"area": "시외", "same_day": True}
    city = random.choice([c for c in CITIES if c != "서울"] + ["옆 도시", "다른 시", "인근 군"])
    if with_km:
        km = random.choice([random.randrange(30, 121, 10), random.randrange(130, 241, 10), random.randrange(250, 501, 10)])
        args["round_trip_km"] = km
        parts = [random.choice([f"{city} 당일 출장, 왕복 {km}km", f"왕복 {km}km 거리 {city}에 당일치기",
                                f"{city}까지 왕복 {km}킬로 당일로 다녀왔어"])]
    else:
        a.append("거리를 몰라 왕복 120km 이내 시외 당일 출장으로 보고 계산했습니다.")
        parts = [random.choice([f"{city}에 당일치기 출장", f"{city} 당일 출장 다녀왔어", f"{ro(city)} 당일 출장"])]
    km = args.get("round_trip_km", 100)
    if km > 240:
        g = grade_part(args, a)
        if g:
            parts.insert(0, g)
    elif random.random() < 0.3:
        g = random.choice(list(GRADES))
        args["grade"] = GRADES[g]
        parts.insert(0, f"{g}이고")
    if random.random() < 0.2:
        args["official_car"] = True
        parts.append(f"{random.choice(CAR)} 탔어")
    elif km > 120 and random.random() < 0.8:
        fare = random.randrange(10_000, 90_001, 1_000)
        args["transport_spent"] = fare
        parts.append(random.choice([f"버스비 {won(fare)}", f"{random.choice(TRANSPORT)} {won(fare)}", f"교통비 {won(fare)} 썼어"]))
    return parts, args, a


def sentence(parts: list[str]) -> str:
    sep = random.choice([", ", ". ", " "])
    return sep.join(parts) + random.choice([". ", ", ", " "]) + random.choice(ASK)


# ── 대화 만들기 ────────────────────────────────────────────────────────────
def call(args: dict) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": CALC, "arguments": args}}]}


def calc_turn(q: str, args: dict, assumptions: list[str]) -> list[dict]:
    args = {"grade": "2급이하", **args}  # grade는 필수 인자: 말하지 않았으면 2급이하
    result = run_tool(CALC, args)
    assert result.startswith("출장 구분"), result
    return [{"role": "user", "content": q}, call(args), {"role": "tool", "name": CALC, "content": result},
            {"role": "assistant", "content": explain(result, assumptions)}]


FOLLOW = {
    "nights": lambda a: (lambda n: (f"{n}박으로 늘리면?", {"nights": n, "days": n + 1}))(a["nights"] + random.randint(1, 2)),
    "city": lambda a: (lambda c: (random.choice([f"{c}면 얼마야?", f"같은 조건으로 {c}면?", f"{ro(c)} 가면 달라져?"]),
                                  {"region": CITIES[c]}))(random.choice(list(CITIES))),
    "grade": lambda a: (random.choice(["직급이 1급인 경우로 다시 계산해줘", "1급 직원 기준 금액은?", "1급으로 바꿔서 계산하면 얼마야?"]), {"grade": "1급"}),
    "lodging": lambda a: (lambda x: (random.choice([f"숙박비가 {won(x)}이었으면?", f"호텔이 {won(x)}면?"]),
                                     {"lodging_spent_per_night": x}))(random.choice([v for v in range(40_000, 150_001, 5_000) if v != 80_000])),  # 8만원은 평가 V24와 같은 문장
    "car": lambda a: (random.choice(["관용차량으로 이동하면 금액이 어떻게 바뀌어?", "회사 차량을 쓰는 경우는?", "업무용 차량 이용 시 다시 계산해줘"]), {"official_car": True}),
    "hours": lambda a: (lambda h: (f"{h}시간이면?", {"hours": h}))(random.choice([2, 3, 5, 6])),
}


def followup() -> list[dict]:
    if random.random() < 0.75:
        parts, args, a = overnight()
        kinds = ["nights", "city", "grade", "lodging", "car"]
    else:
        parts, args, a = city_trip()
        kinds = ["hours", "car"]
    first = calc_turn(sentence(parts), args, a)
    kind = random.choice([k for k in kinds if not (k == "car" and args.get("official_car"))
                          and not (k == "grade" and args.get("grade") == "1급")])
    q2, change = FOLLOW[kind](args)
    args2 = {**args, **change}
    if kind == "car":
        args2.pop("transport_spent", None)
    a2 = [x for x in a if not (kind == "grade" and "직급" in x) and not (kind == "lodging" and "숙박비" in x)]
    return first + calc_turn(q2, args2, a2)


CONTEXTLESS = ["관용차 쓰면 얼마로 바뀌어?", "1박 더 하면?", "숙소를 더 싼 데로 잡으면?", "1급이면 얼마야?", "부산이면?",
               "3박으로 늘리면 얼마야?", "회사 차 쓰면 다시 계산해줘", "숙박비 10만원이면?", "그럼 당일로 다녀오면?", "KTX 타면 얼마 더 나와?"]


def ask_context() -> list[dict]:
    """I-04: 앞 대화 없이 후속 질문만 오면 추측해서 계산하지 않고 되묻는다."""
    return [{"role": "user", "content": random.choice(CONTEXTLESS)},
            {"role": "assistant", "content": ASK_CONTEXT}]


def refusal() -> list[dict]:
    q = random.choice(OFF_TOPIC) + random.choice(OFF_SUFFIX)
    return [{"role": "user", "content": q}, {"role": "assistant", "content": REFUSAL}]


def example(turns: list[dict], kind: str) -> dict:
    return {"kind": kind, "messages": [{"role": "system", "content": SHORT_SYSTEM}, *turns], "tools": TOOLS}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    random.seed(ap.parse_args().seed)
    plan = [("overnight", 450, lambda: overnight()), ("long_stay", 120, lambda: overnight(True)),
            ("city", 120, city_trip), ("day_km", 150, lambda: day_trip(True)), ("day_nokm", 30, lambda: day_trip(False))]
    rows, seen = [], set()
    for kind, n, gen in plan:
        while sum(r["kind"] == kind for r in rows) < n:
            parts, args, a = gen()
            q = sentence(parts)
            if q in seen:
                continue
            seen.add(q)
            rows.append(example(calc_turn(q, args, a), kind))
    rows += [example(followup(), "followup") for _ in range(300)]   # v1: 후속 질문에서 앞 인자를 잃음 (V22, V24)
    rows += [example(ask_context(), "ask_context") for _ in range(60)]
    rows += [example(refusal(), "refusal") for _ in range(80)]
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "calc.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(rows)}개 → {OUT / 'calc.jsonl'}")


if __name__ == "__main__":
    main()
