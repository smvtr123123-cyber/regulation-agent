"""Evaluator 구현: bench/agent_eval.py를 짧은 프롬프트로 별도 프로세스에서 돌리고 결과 JSON을 읽는다."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from ..domain.metrics import EvalMetrics

ROOT = Path(__file__).resolve().parents[5]


class AgentEvalRunner:
    def evaluate(self, model: str) -> tuple[EvalMetrics, str]:
        p = subprocess.run([sys.executable, str(ROOT / "bench/agent_eval.py"), "--model", model, "--prompt", "short"],
                           capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        m = re.search(r"저장: (.+\.md)", p.stdout)
        if p.returncode != 0 or not m:
            raise RuntimeError(f"평가 실패: {(p.stderr or p.stdout).strip()[-400:]}")
        result = Path(m.group(1).strip()).with_suffix(".json")
        items = json.loads(result.read_text(encoding="utf-8"))["items"]
        return EvalMetrics.from_items(items), str(result.relative_to(ROOT)).replace("\\", "/")
