# language: ko
# UC-06 외부 에이전트에 도구 제공 (MCP stdio) — 결정적
@UC-06 @결정적
기능: MCP로 도구 제공
  외부 에이전트 앱으로서 이 서버를 연결하면
  여비 계산과 규정 검색 도구를 직접 쓰고 싶다

  배경:
    조건 MCP 클라이언트가 stdio로 regulation-agent 서버에 연결했다

  @UC-06-S01
  시나리오: 도구 목록과 자료 목록을 알려준다
    만약 도구 목록과 자료 목록을 요청하면
    그러면 도구 "calculate_travel_expense"와 "search_regulation"이 있다
    그리고 두 도구 모두 읽기 전용(readOnlyHint)이다
    그리고 자료 "regulations://sources"가 있다

  @UC-06-S02
  시나리오: 여비 계산 도구를 부르면 계산기와 같은 결과를 준다
    만약 grade="2급이하", area="시외", round_trip_km=400, same_day=false, days=2, nights=1, region="광역시", lodging_spent_per_night=70000, transport_spent=54000으로 부르면
    그러면 결과에 "합계: 224,000원"이 있다

  @UC-06-S03
  시나리오: 허용되지 않은 값은 스키마 오류로 거부한다
    만약 grade="부장"으로 여비 계산 도구를 부르면
    그러면 오류 응답을 받는다
    그리고 서버는 계속 동작한다

  @UC-06-S04
  시나리오: 규정 목록 자료를 읽는다
    만약 "regulations://sources"를 읽으면
    그러면 대상 규정 5종 이름이 있다
