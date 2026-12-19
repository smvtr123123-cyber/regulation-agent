"""포트 — 파이프라인이 바깥 세상에 바라는 것 (ADR-017). 실제 구현은 adapter, 테스트는 가짜."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..domain.metrics import EvalMetrics
from ..domain.run import TrainingRun


class TrainingData(Protocol):
    def problems(self) -> list[str]: ...                       # 검사 오류 (없으면 빈 목록)
    def files(self) -> dict[str, Path]: ...                     # 이름 → 경로
    def file_shas(self) -> dict[str, str]: ...                  # 이름 → sha256


class TrainingPlatform(Protocol):
    def quota(self) -> tuple[float, str]: ...                   # (남은 GPU 시간, 초기화 시각)
    def dataset_fingerprint(self) -> str | None: ...            # 데이터셋 최신 버전 지문 (없으면 None)
    def upload_dataset(self, files: dict[str, Path], fingerprint: str) -> str: ...   # 결과 메모
    def push_kernel(self, run: TrainingRun, kind: str) -> str: ...   # kind: "train" | "merge" → 노트북 ref
    def kernel_status(self, ref: str) -> str: ...               # "queued" | "running" | "complete" | "error"
    def kernel_log(self, ref: str) -> str: ...
    def download_output(self, ref: str, dest: Path) -> dict[str, Path]: ...  # "gguf"/"adapter"/"report"/"loss" → 경로


class ModelRuntime(Protocol):
    def register(self, gguf: Path, name: str) -> None: ...
    def template_source(self, name: str) -> str: ...            # "gguf" (GGUF 내장) | "go"


class Evaluator(Protocol):
    def evaluate(self, model: str) -> tuple[EvalMetrics, str]: ...   # (지표, 결과 파일 경로)


class ModelRegistry(Protocol):
    def upload(self, run: TrainingRun, public: bool) -> str: ...   # 모델 페이지 주소


class RunStore(Protocol):
    def load(self, run_id: str) -> TrainingRun | None: ...
    def save(self, run: TrainingRun) -> None: ...
    def run_dir(self, run_id: str) -> Path: ...
    def baseline(self, model: str) -> tuple[EvalMetrics | None, str]: ...   # (이전 공개 모델 지표, 버전 이름)
    def write_report(self, run: TrainingRun, text: str) -> str: ...
    def record_release(self, run: TrainingRun, url: str) -> None: ...


class Waiter(Protocol):
    def wait(self, seconds: float) -> None: ...
