"""UC-02 조건을 바꿔 다시 계산 — features/followup.feature (LLM 시나리오).

모델을 직접 부르지 않고 bench/agent_eval.py 의 최근 결과로 판정한다 (ADR-015). 단계 정의는 conftest.py 공통 단계.
실행: uv run pytest tests/acceptance --llm
"""

from pytest_bdd import scenarios

scenarios("followup.feature")
