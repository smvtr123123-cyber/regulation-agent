"""5단계 추적성 검사: Gherkin 시나리오 1개 = 테스트 1개.

- features/ 의 모든 .feature 가 tests/acceptance 에서 scenarios() 로 실행된다 (→ 시나리오마다 테스트 함수가 생긴다).
- 모든 시나리오에 ID 태그(@UC-xx-Syy)가 정확히 하나 있고, 기능의 UC 번호와 맞고, 겹치지 않는다.
- UC명세서의 유스케이스가 시나리오 파일과 연결돼 있다 (UC-07 은 차기 작성으로 예외).
"""

from __future__ import annotations

import re
from pathlib import Path

from gherkin.parser import Parser

ROOT = Path(__file__).resolve().parents[1]
FEATURES = sorted((ROOT / "features").glob("*.feature"))
ID = re.compile(r"^@(UC-\d+)-S\d+$")


def _scenarios():
    for f in FEATURES:
        doc = Parser().parse(f.read_text(encoding="utf-8"))
        feat = doc["feature"]
        uc = next(t["name"][1:] for t in feat["tags"] if re.fullmatch(r"@UC-\d+", t["name"]))
        for child in feat["children"]:
            if "scenario" in child:
                yield f.name, uc, child["scenario"]


def test_every_feature_is_bound_to_tests():
    code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests/acceptance").glob("test_*.py"))
    bound = set(re.findall(r'scenarios\("([^"]+\.feature)"\)', code))
    assert {f.name for f in FEATURES} <= bound, f"테스트에 연결되지 않은 시나리오 파일: {sorted({f.name for f in FEATURES} - bound)}"


def test_every_scenario_has_one_unique_id_matching_its_uc():
    seen: dict[str, str] = {}
    problems = []
    for fname, uc, sc in _scenarios():
        ids = [t["name"] for t in sc["tags"] if ID.match(t["name"])]
        if len(ids) != 1:
            problems.append(f"{fname} '{sc['name']}': ID 태그 {len(ids)}개")
            continue
        sid = ids[0][1:]
        if not sid.startswith(uc + "-"):
            problems.append(f"{fname} {sid}: 기능은 {uc}")
        if sid in seen:
            problems.append(f"{sid} 중복: {seen[sid]} / {fname}")
        seen[sid] = fname
    assert not problems, "\n".join(problems)


def test_use_cases_have_scenarios():
    spec = (ROOT / "docs/requirements/UC명세서.md").read_text(encoding="utf-8")
    ucs = set(re.findall(r"^\| (UC-\d+) \|", spec, re.M)) - {"UC-07"}  # UC-07 규정 수집은 차기 작성 (수동 점검)
    covered = {uc for _, uc, _ in _scenarios()}
    assert ucs <= covered, f"시나리오가 없는 유스케이스: {sorted(ucs - covered)}"
