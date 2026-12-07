"""에이전트 평가: 도구를 맞게 골랐는지 + 답에 기대 금액/핵심어가 들어 있는지.

사용: uv run python bench/agent_bench.py
"""

import json
import time
from pathlib import Path

from regulation_agent.agent import run

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    rows = [json.loads(x) for x in (ROOT / "eval/agent_v0.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    out, tool_ok, ans_ok = [], 0, 0
    for row in rows:
        r = run(row["q"])
        used = [s.tool for s in r.steps]
        t_ok = (row["tool"] == "any" and used) or (row["tool"] == "none" and not used) or row["tool"] in used
        a_ok = row["amount"] in r.answer
        tool_ok += bool(t_ok)
        ans_ok += a_ok
        out.append(f"| {row['id']} | {'O' if t_ok else 'X'} | {'O' if a_ok else 'X'} | {', '.join(used) or '-'} | {r.seconds:.1f} | {r.answer.replace(chr(10), ' ')[:120]} |")
        print(out[-1])
    n = len(rows)
    md = [f"# 에이전트 평가 ({time.strftime('%Y-%m-%d %H:%M')})", "",
          f"- 도구 선택 정확도: {tool_ok}/{n} ({tool_ok / n:.0%})",
          f"- 답 속 기대값 포함: {ans_ok}/{n} ({ans_ok / n:.0%})", "",
          "| id | 도구 | 답 | 쓴 도구 | 초 | 답(앞부분) |", "|---|---|---|---|---|---|", *out]
    path = ROOT / f"bench/results/agent_{time.strftime('%Y%m%d_%H%M%S')}.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:4]), "\n저장:", path)


if __name__ == "__main__":
    main()
