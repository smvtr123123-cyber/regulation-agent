"""UC-08 11단계: 사람이 리포트를 본 뒤 실행하는 공개 (ADR-020). 기본 비공개."""
from __future__ import annotations

from datetime import datetime

from ..domain.diagnosis import redact
from .ports import ModelRegistry, RunStore
from .run_pipeline import PipelineStopped


def publish(run_id: str, store: RunStore, registry: ModelRegistry, *, public: bool = False, force: bool = False,
            secrets: list[str] | None = None) -> str:
    run = store.load(run_id)
    if run is None:
        raise PipelineStopped(f"실행 기록이 없습니다: {run_id}")
    if not run.can_publish(force):
        reasons = "; ".join((run.gate or {}).get("reasons", [])) or "비교·검문 단계가 끝나지 않음"
        raise PipelineStopped(f"회귀 검문 실패로 공개 거부: {reasons} (넘기려면 --force)")
    url = registry.upload(run, public)
    run.published = {"url": url, "public": public, "forced": force and not (run.gate or {}).get("passed"),
                      "at": datetime.now().isoformat(timespec="seconds")}
    store.save(run)
    store.record_release(run, url)
    return redact(url, secrets or [])
