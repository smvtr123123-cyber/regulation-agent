"""터미널에서 에이전트에게 질문하기 (입력 채널).  사용: uv run python scripts/ask.py "질문" """

from __future__ import annotations

import sys

from ..conversation.application.loop_agent import run


def main(argv: list[str] | None = None) -> None:
    q = " ".join(sys.argv[1:] if argv is None else argv) or input("질문: ")
    r = run(q, verbose=True)
    print(f"\n{r.answer}\n({r.seconds:.1f}초, 도구 {len(r.steps)}회)")
