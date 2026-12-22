"""학습 파이프라인 진입점 (UC-08).

    uv run python -m regulation_agent.lab.pipeline run --name ko-toolcall-4b --version v2
    uv run python -m regulation_agent.lab.pipeline status --name ko-toolcall-4b --version v2
    uv run python -m regulation_agent.lab.pipeline publish --name ko-toolcall-4b --version v2 [--public] [--force]

기다리는 동안(학습 수 시간) 이 프로세스가 10분 간격으로 Kaggle을 확인한다 (ADR-019).
진행 기록: runs/<실행ID>/pipeline.log, run.json
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from .application.publish import publish
from .application.run_pipeline import Deps, PipelineStopped, run_pipeline
from .domain.diagnosis import redact
from .domain.run import RunId

ROOT = Path(__file__).resolve().parents[4]


class SleepWaiter:
    def wait(self, seconds: float) -> None:
        time.sleep(seconds)


def main() -> None:
    ap = argparse.ArgumentParser(prog="pipeline")
    ap.add_argument("command", choices=["run", "status", "publish"])
    ap.add_argument("--name", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--public", action="store_true", help="publish: 공개 저장소로 (기본 비공개)")
    ap.add_argument("--force", action="store_true", help="publish: 회귀 검문 실패도 공개 (실행 기록에 남음)")
    ap.add_argument("--poll-minutes", type=float, default=10)
    ap.add_argument("--estimate-hours", type=float, default=5.5, help="예상 학습 시간 (GPU 남은 시간 확인용)")
    a = ap.parse_args()
    load_dotenv(ROOT / ".env")
    secrets = [os.environ.get(k, "") for k in ("KAGGLE_API_TOKEN", "KAGGLE_KEY", "HF_TOKEN")]
    run_id = RunId.of(a.name, a.version)

    from .adapter.run_store import FileRunStore
    store = FileRunStore(ROOT)
    log = store.run_dir(str(run_id)) / "pipeline.log"

    def say(msg: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {redact(msg, secrets)}"
        print(line, flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    try:
        if a.command == "status":
            run = store.load(str(run_id))
            if not run:
                raise PipelineStopped(f"실행 기록 없음: {run_id}")
            for r in run.records.values():
                print(f"{r.status.value:5} {r.stage.value:10} {r.note}")
            return
        if a.command == "publish":
            from .adapter.huggingface import HfRegistry
            say("공개 완료: " + publish(str(run_id), store, HfRegistry(), public=a.public, force=a.force, secrets=secrets))
            return
        from .adapter.evaluator import AgentEvalRunner
        from .adapter.kaggle import KaggleCli
        from .adapter.ollama import OllamaRuntime
        from .adapter.sft_data import SftData
        deps = Deps(SftData(), KaggleCli(), OllamaRuntime(), AgentEvalRunner(), store, SleepWaiter(), say, secrets,
                    poll_seconds=a.poll_minutes * 60, estimate_hours=a.estimate_hours)
        run = run_pipeline(run_id, deps)
        say(f"끝: 리포트 {run.artifacts.get('report')} — 공개는 리포트 확인 후 publish 명령")
    except (PipelineStopped, RuntimeError, FileNotFoundError) as e:
        say(f"멈춤: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
