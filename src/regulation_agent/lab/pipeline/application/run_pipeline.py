"""UC-08 기본 흐름 2~10단계. 단계마다 run.json을 저장하고, 다시 시작하면 끝난 단계는 건너뛴다 (ADR-018)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..domain.diagnosis import QuotaPolicy, diagnose, redact
from ..domain.metrics import RegressionGate, compare, render_report
from ..domain.run import Fingerprint, RunId, Stage, TrainingRun
from .ports import Evaluator, ModelRuntime, RunStore, TrainingData, TrainingPlatform, Waiter


class PipelineStopped(Exception):
    """사람이 확인해야 해서 멈춘다. 메시지가 실행 기록에 남는다."""


@dataclass
class Deps:
    data: TrainingData
    platform: TrainingPlatform
    runtime: ModelRuntime
    evaluator: Evaluator
    store: RunStore
    waiter: Waiter
    say: Callable[[str], None] = print
    secrets: list[str] = field(default_factory=list)
    estimate_hours: float = 5.5          # 4주차 학습 284분 + 합치기
    poll_seconds: float = 600            # ADR-019: 10분 간격
    max_wait_hours: float = 13           # Kaggle 1회 실행 한도 12시간 + 대기열


Skip = type("Skip", (str,), {})          # 단계 함수가 Skip("이유")를 돌려주면 '건너뜀'으로 기록


def _check(run: TrainingRun, d: Deps) -> str:
    problems = d.data.problems()
    if problems:
        raise PipelineStopped(f"학습 데이터 검사 실패: {len(problems)}건 — " + "; ".join(problems[:3]))
    run.data_files = d.data.file_shas()
    run.fingerprint = Fingerprint.combine(run.data_files)
    return f"파일 {len(run.data_files)}개, 지문 {str(run.fingerprint)[:12]}…"


def _dataset(run: TrainingRun, d: Deps) -> str:
    if d.platform.dataset_fingerprint() == str(run.fingerprint):
        return Skip("데이터셋 최신 버전과 지문이 같아 올리지 않음")
    return d.platform.upload_dataset(d.data.files(), str(run.fingerprint))


def _train(run: TrainingRun, d: Deps) -> str:
    remaining, reset = d.platform.quota()
    if not QuotaPolicy().allows(remaining, d.estimate_hours):
        raise PipelineStopped(f"GPU 시간 부족: 남은 {remaining:.1f}시간 < 예상 {d.estimate_hours:.1f}시간×1.2 (초기화 {reset})")
    run.kernels["train"] = d.platform.push_kernel(run, "train")
    return f"{run.kernels['train']} 실행 시작 (남은 GPU {remaining:.1f}시간)"


def _wait_for(ref: str, d: Deps) -> None:
    polls = int(d.max_wait_hours * 3600 / d.poll_seconds) + 1
    for i in range(polls):
        status = d.platform.kernel_status(ref)
        if status == "complete":
            return
        if status == "error":
            raise PipelineStopped(f"Kaggle 실행 실패 ({ref}) — 원인: {diagnose(d.platform.kernel_log(ref))}")
        if i % 6 == 0:
            d.say(f"  {ref}: {status} … ({i * d.poll_seconds / 60:.0f}분 경과)")
        d.waiter.wait(d.poll_seconds)
    raise PipelineStopped(f"{d.max_wait_hours}시간이 지나도 끝나지 않음 ({ref})")


def _wait(run: TrainingRun, d: Deps) -> str:
    _wait_for(run.kernels["train"], d)
    return "학습 노트북 완료"


def _download(run: TrainingRun, d: Deps) -> str:
    out = d.store.run_dir(str(run.run_id)) / "output"
    files = d.platform.download_output(run.kernels["train"], out)
    note = ""
    if "gguf" not in files:
        if "adapter" not in files:
            raise PipelineStopped("Kaggle 결과에 어댑터도 GGUF도 없음")
        d.say("  어댑터만 있고 GGUF가 없어 합치기 전용 노트북을 실행합니다 (UC-08 5b)")
        run.kernels["merge"] = d.platform.push_kernel(run, "merge")
        d.store.save(run)
        _wait_for(run.kernels["merge"], d)
        files = {**files, **d.platform.download_output(run.kernels["merge"], out)}
        if "gguf" not in files:
            raise PipelineStopped("합치기 노트북 결과에도 GGUF가 없음")
        note = " (합치기 전용 노트북 사용)"
    run.artifacts.update({k: str(v) for k, v in files.items()})
    return "받은 파일: " + ", ".join(sorted(files)) + note


def _register(run: TrainingRun, d: Deps) -> str:
    from pathlib import Path
    d.runtime.register(Path(run.artifacts["gguf"]), run.model_tag)
    source = d.runtime.template_source(run.model_tag)
    if source != "gguf":
        raise PipelineStopped(f"템플릿 불일치: {run.model_tag}가 GGUF 내장 템플릿이 아니라 {source} 템플릿을 씀 — 평가하지 않음")
    return f"Ollama {run.model_tag} 등록, GGUF 내장 템플릿 확인"


def _evaluate(run: TrainingRun, d: Deps) -> str:
    metrics, path = d.evaluator.evaluate(run.model_tag)
    run.metrics, run.artifacts["eval"] = metrics.to_dict(), path
    return ", ".join(f"{k} {v:g}%" for k, v in metrics.rates.items())


def _compare(run: TrainingRun, d: Deps) -> str:
    from ..domain.metrics import EvalMetrics
    base, base_name = d.store.baseline(run.run_id.model)
    new = EvalMetrics.from_dict(run.metrics)
    gate = RegressionGate().check(base, new)
    run.baseline, run.gate = base_name, gate.to_dict()
    report = render_report(str(run.run_id), base_name, compare(base, new), gate)
    run.artifacts["report"] = d.store.write_report(run, redact(report, d.secrets))
    return "회귀 검문 통과" if gate.passed else "회귀 검문 실패 — 공개 불가: " + "; ".join(gate.reasons)


STEPS: dict[Stage, Callable[[TrainingRun, Deps], str]] = {
    Stage.CHECK: _check, Stage.DATASET: _dataset, Stage.TRAIN: _train, Stage.WAIT: _wait,
    Stage.DOWNLOAD: _download, Stage.REGISTER: _register, Stage.EVALUATE: _evaluate, Stage.COMPARE: _compare,
}


def run_pipeline(run_id: RunId, d: Deps) -> TrainingRun:
    run = d.store.load(str(run_id)) or TrainingRun(run_id)
    say = lambda m: d.say(redact(m, d.secrets))  # noqa: E731
    while (stage := run.next_stage()) is not None:
        run.start(stage)
        say(f"[{stage.value}] 시작")
        try:
            note = STEPS[stage](run, d)
        except PipelineStopped as e:
            run.fail(stage, redact(str(e), d.secrets))
            d.store.save(run)
            say(f"[{stage.value}] 멈춤: {e}")
            raise
        (run.skip if isinstance(note, Skip) else run.complete)(stage, redact(str(note), d.secrets))
        d.store.save(run)
        say(f"[{stage.value}] {'건너뜀' if isinstance(note, Skip) else '완료'}: {note}")
    return run
