"""추적성 표 만들기 (5단계): 유스케이스 → 시나리오 → 테스트 → 결과.

인수 테스트를 --llm 으로 한 번 돌려(JUnit XML) 시나리오 ID별 결과를 모으고,
docs/requirements/추적성.md 를 다시 쓴다. LLM 시나리오는 가장 최근 평가 결과(bench/results/*.json) 기준이다.

사용: uv run python scripts/make_traceability.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

from gherkin.parser import Parser

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/requirements/추적성.md"


def scenarios():
    rows = []
    for f in sorted((ROOT / "features").glob("*.feature")):
        feat = Parser().parse(f.read_text(encoding="utf-8"))["feature"]
        ftags = [t["name"][1:] for t in feat["tags"]]
        for child in feat["children"]:
            sc = child.get("scenario")
            if not sc:
                continue
            tags = ftags + [t["name"][1:] for t in sc["tags"]]
            sid = next(t for t in tags if re.fullmatch(r"UC-\d+-S\d+", t))
            kind = "수동" if "수동" in tags else ("LLM (평가셋)" if "llm" in tags else "결정적")
            cases = sum(len(e["tableBody"]) for e in sc.get("examples", [])) or 1
            rows.append({"id": sid, "uc": sid.rsplit("-", 1)[0], "name": sc["name"], "file": f.name, "kind": kind,
                         "rules": ", ".join(t for t in tags if t.startswith("BR-")), "cases": cases,
                         "issue": ", ".join(t.replace("열린이슈-", "") for t in tags if t.startswith("열린이슈-"))})
    return rows


def run_tests() -> dict[str, dict]:
    with tempfile.TemporaryDirectory() as d:
        xml = Path(d) / "r.xml"
        subprocess.run([sys.executable, "-m", "pytest", "tests/acceptance", "--llm", "-q", "-p", "no:cacheprovider",
                        f"--junitxml={xml}", "-o", "junit_family=xunit1"], cwd=ROOT, capture_output=True)
        tree = ET.parse(xml)
    res: dict[str, dict] = defaultdict(lambda: {"pass": 0, "fail": 0, "skip": 0, "tests": set(), "why": []})
    for tc in tree.iter("testcase"):
        prop = tc.find("properties/property[@name='scenario']")
        if prop is None:
            continue
        r = res[prop.get("value")]
        r["tests"].add(f"{tc.get('file') or tc.get('classname')}::{tc.get('name').split('[')[0]}")
        if tc.find("failure") is not None or tc.find("error") is not None:
            r["fail"] += 1
            el = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            msg = (el.get("message") or "").splitlines()[0].removeprefix("AssertionError: ").replace("|", "/")[:80]
            r["why"].append(msg)
        elif tc.find("skipped") is not None:
            r["skip"] += 1
        else:
            r["pass"] += 1
    return res


def status(r: dict, cases: int) -> str:
    if not (r["pass"] or r["fail"] or r["skip"]):
        return "**테스트 없음**"
    if r["skip"] and not (r["pass"] or r["fail"]):
        return "⏸ 수동"
    if r["fail"]:
        return f"❌ {r['pass']}/{cases}"
    return f"✅ {r['pass']}/{cases}"


def latest_eval() -> str:
    files = sorted((ROOT / "bench/results").glob("agent_v1_*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        return "(평가 결과 없음)"
    d = json.loads(files[-1].read_text(encoding="utf-8"))
    return f"`{files[-1].name}` — 모델 `{d['model']}`, 프롬프트 {d['prompt']}"


def main() -> None:
    rows, res = scenarios(), run_tests()
    missing = [r["id"] for r in rows if r["id"] not in res]
    by_uc = defaultdict(list)
    for r in rows:
        by_uc[r["uc"]].append(r)

    out = [
        "# 추적성 표 — 유스케이스 → 시나리오 → 테스트 → 결과",
        "",
        f"> 자동 생성: `uv run python scripts/make_traceability.py` ({time.strftime('%Y-%m-%d %H:%M')}). 손으로 고치지 않는다.",
        ">",
        "> - 시나리오 1개 = 테스트 함수 1개. 시나리오 개요(예 표)는 한 함수가 행마다 한 번씩 돈다 (`통과/행 수`).",
        "> - **결정적**: 코드만으로 판정, 100% 통과가 기준 (ADR-015).",
        f"> - **LLM (평가셋)**: 모델을 직접 부르지 않고 최근 평가 결과로 판정 — {latest_eval()}.",
        ">   ❌는 '목표 미달'이며 파인튜닝으로 올릴 대상이다. 코드 회귀가 아니다.",
        "> - **수동**: 평가셋에 해당 문항이 없어 자동 판정 수단이 없다.",
        "",
    ]
    total = defaultdict(lambda: [0, 0])
    for uc in sorted(by_uc):
        out += [f"## {uc}", "", "| 시나리오 | 내용 | 규칙 | 판정 | 테스트 | 결과 |", "|---|---|---|---|---|---|"]
        for r in by_uc[uc]:
            x = res.get(r["id"], {"pass": 0, "fail": 0, "skip": 0, "tests": set(), "why": []})
            test = ", ".join(f"`{t.split('::')[-1]}`" for t in sorted(x["tests"])) or "**없음**"
            st = status(x, r["cases"])
            why = f" — {x['why'][0]}" if x["why"] else ""
            name = r["name"] + (f" ({r['issue']} 회귀 방지)" if r["issue"] else "")
            out.append(f"| {r['id']} | {name} | {r['rules'] or '-'} | {r['kind']} | {test} | {st}{why} |")
            total[r["kind"]][0] += 1
            total[r["kind"]][1] += st.startswith("✅")
        out.append("")
    out += ["## 요약", "", "| 판정 방식 | 시나리오 | 통과 |", "|---|---|---|"]
    out += [f"| {k} | {n} | {p} |" for k, (n, p) in sorted(total.items())]
    if missing:
        out += ["", f"**테스트가 없는 시나리오:** {', '.join(missing)}"]
    out += ["", "UC-07 규정 원문 수집·색인 갱신은 UC명세서에서 차기 작성으로 남겨 시나리오가 없다."]
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[-8:]), "\n저장:", OUT)


if __name__ == "__main__":
    main()
