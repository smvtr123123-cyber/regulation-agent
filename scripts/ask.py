"""터미널에서 에이전트에게 질문하기.  사용: uv run python scripts/ask.py "질문" """

import sys

from regulation_agent.agent import run

if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or input("질문: ")
    r = run(q, verbose=True)
    print(f"\n{r.answer}\n({r.seconds:.1f}초, 도구 {len(r.steps)}회)")
