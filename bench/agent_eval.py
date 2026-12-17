"""에이전트 평가 v1 (40문항, 학습 데이터와 겹치지 않게 손으로 쓴 평가셋 eval/agent_v1.jsonl).

채점 항목
- 도구: 계산 문항은 계산기, 규정 문항은 검색, 범위 밖 문항은 도구 없음
- 인자: 계산 문항에서 정답 인자(직급·시내/시외·일수·지역·금액 등)를 모두 맞게 넣었는지
- 답: 계산 문항은 정답 합계 금액, 규정 문항은 정답 조항 번호, 범위 밖 문항은 "확인할 수 없"이 답에 있는지

사용: uv run python bench/agent_eval.py --model qwen3:4b-instruct --prompt long|short [--limit N]
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from regulation_agent.conversation.application import loop_agent as agent
from regulation_agent.conversation.application.tool_executor import run_tool
from regulation_agent.conversation.domain.answer_check import mentions_amount as has_amount  # 제품의 금액 검사와 같은 기준
from regulation_agent.conversation.domain.scope import SHORT_SYSTEM, SYSTEM

ROOT = Path(__file__).resolve().parents[1]
TOTAL = re.compile(r"합계: ([\d,]+)원")
CALC, SEARCH = "calculate_travel_expense", "search_regulation"


def expected_total(args: dict) -> int:
    return int(TOTAL.search(run_tool(CALC, {"grade": "2급이하", **args})).group(1).replace(",", ""))


def args_ok(expected: dict, got: dict) -> bool:
    got = {"grade": "2급이하", **got}  # 직급을 말하지 않은 질문은 2급이하 가정이 정답
    for k, v in expected.items():
        g = got.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if g is None or abs(float(g) - v) > 0.5:
                return False
        elif g != v:
            return False
    return True


def score(row: dict, r: agent.AgentResult) -> dict:
    used = [s.tool for s in r.steps]
    t = row["type"]
    if t == "calc":
        calls = [s for s in r.steps if s.tool == CALC]
        tool = CALC in used
        arg = bool(calls) and args_ok(row["args"], calls[-1].args)
        ans = has_amount(r.answer, expected_total(row["args"]))
    elif t == "search":
        tool, arg = SEARCH in used, None
        ans = any(e in r.answer for e in row["expect"])
    else:
        tool, arg = not used, None
        ans = "확인할 수 없" in r.answer
    return {"tool": tool, "arg": arg, "ans": ans, "used": used}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=agent.MODEL)
    ap.add_argument("--prompt", choices=["long", "short"], default="long")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    system = SYSTEM if a.prompt == "long" else SHORT_SYSTEM

    rows = [json.loads(x) for x in (ROOT / "eval/agent_v1.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = rows[: a.limit] if a.limit else rows
    lines, res, secs, items = [], [], 0.0, []
    for row in rows:
        history: list[dict] = []
        for h in row.get("history", []):  # 이어지는 질문: 앞 질문을 같은 모델로 먼저 돌린다
            history = agent.run(h, model=a.model, system=system, history=history).messages
        r = agent.run(row["q"], model=a.model, system=system, history=history)
        s = score(row, r)
        res.append((row, s))
        secs += r.seconds
        items.append({"id": row["id"], "type": row["type"], "q": row["q"], **s, "answer": r.answer, "seconds": round(r.seconds, 1),
                      "calls": [{"tool": st.tool, "args": st.args} for st in r.steps]})
        mark = lambda v: "-" if v is None else ("O" if v else "X")  # noqa: E731
        lines.append(f"| {row['id']} | {row['type']} | {mark(s['tool'])} | {mark(s['arg'])} | {mark(s['ans'])} | "
                     f"{', '.join(s['used']) or '-'} | {r.seconds:.1f} | {r.answer.replace(chr(10), ' ')[:90]} |")
        print(lines[-1], flush=True)

    def rate(key: str, types: tuple[str, ...] = ("calc", "search", "refuse")) -> str:
        xs = [s[key] for row, s in res if row["type"] in types and s[key] is not None]
        return f"{sum(xs)}/{len(xs)} ({sum(xs) / len(xs):.0%})" if xs else "-"

    summary = [
        f"# 에이전트 평가 v1 — {a.model}, 프롬프트 {a.prompt} ({time.strftime('%Y-%m-%d %H:%M')})", "",
        "| 지표 | 결과 |", "|---|---|",
        f"| 도구 선택 (전체) | {rate('tool')} |",
        f"| 계산 인자 정확도 | {rate('arg', ('calc',))} |",
        f"| 계산 답 금액 정확도 | {rate('ans', ('calc',))} |",
        f"| 규정 답 조항 포함 | {rate('ans', ('search',))} |",
        f"| 범위 밖 거절 | {rate('ans', ('refuse',))} |",
        f"| 답 정확도 (전체) | {rate('ans')} |",
        f"| 평균 응답(초) | {secs / len(res):.1f} |", "",
        "| id | 유형 | 도구 | 인자 | 답 | 쓴 도구 | 초 | 답(앞부분) |", "|---|---|---|---|---|---|---|---|", *lines,
    ]
    tag = a.model.replace(":", "-").replace("/", "_")
    path = ROOT / f"bench/results/agent_v1_{tag}_{a.prompt}_{time.strftime('%Y%m%d_%H%M%S')}.md"
    path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    # 문항별 상세 (LLM 시나리오 판정용, ADR-015: tests/acceptance 가 가장 최근 파일을 읽는다)
    path.with_suffix(".json").write_text(json.dumps({"model": a.model, "prompt": a.prompt, "items": items},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(summary[2:11]), "\n저장:", path)


if __name__ == "__main__":
    main()
