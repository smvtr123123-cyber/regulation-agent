"""실행 기록 애그리거트 (domain-context.md BC-5). 표준 라이브러리만 쓴다."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Stage(str, Enum):
    CHECK = "데이터 검사"
    DATASET = "데이터셋 업로드"
    TRAIN = "학습 실행"
    WAIT = "대기"
    DOWNLOAD = "내려받기"
    REGISTER = "등록"
    EVALUATE = "평가"
    COMPARE = "비교·검문"


STAGES = list(Stage)


class Status(str, Enum):
    PENDING = "대기"
    RUNNING = "진행 중"
    DONE = "완료"
    SKIPPED = "건너뜀"
    FAILED = "실패"


FINISHED = (Status.DONE, Status.SKIPPED)
_RUN_ID = re.compile(r"^[a-z0-9]+(?:[-.][a-z0-9]+)*-v\d+$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class RunId:
    value: str

    def __post_init__(self):
        if not _RUN_ID.match(self.value):
            raise ValueError(f"실행 ID 형식은 <모델>-v<번호> 입니다: {self.value!r}")

    @classmethod
    def of(cls, model: str, version: str) -> "RunId":
        return cls(f"{model}-{version}")

    @property
    def model(self) -> str:
        return self.value.rsplit("-v", 1)[0]

    @property
    def version(self) -> str:
        return "v" + self.value.rsplit("-v", 1)[1]

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Fingerprint:
    value: str

    def __post_init__(self):
        if not _HEX64.match(self.value):
            raise ValueError(f"데이터 지문은 64자리 16진수입니다: {self.value!r}")

    @classmethod
    def of_bytes(cls, data: bytes) -> "Fingerprint":
        return cls(hashlib.sha256(data).hexdigest())

    @classmethod
    def combine(cls, files: dict[str, str]) -> "Fingerprint":
        """파일별 지문 {이름: sha256} → 데이터 전체 지문. 이름 순서와 무관하게 같다."""
        return cls.of_bytes("\n".join(f"{k}:{files[k]}" for k in sorted(files)).encode())

    def __str__(self) -> str:
        return self.value


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class StageRecord:
    stage: Stage
    status: Status = Status.PENDING
    note: str = ""
    started: str = ""
    ended: str = ""


@dataclass
class TrainingRun:
    """파이프라인 1회 실행. 불변식 INV-P1~P4."""
    run_id: RunId
    fingerprint: Fingerprint | None = None
    data_files: dict[str, str] = field(default_factory=dict)   # 파일 이름 → sha256 (노트북에 박는 값)
    records: dict[Stage, StageRecord] = field(default_factory=lambda: {s: StageRecord(s) for s in STAGES})
    kernels: dict[str, str] = field(default_factory=dict)      # "train"/"merge" → Kaggle 노트북 ref
    artifacts: dict[str, str] = field(default_factory=dict)
    metrics: dict | None = None
    baseline: str = ""                                          # 비교한 이전 공개 버전
    gate: dict | None = None                                    # {"passed": bool, "reasons": [...]}
    published: dict | None = None

    # INV-P1, P2, P4: 다음 단계는 앞에서부터 처음으로 끝나지 않은 단계. 실패한 단계는 다시 시작할 때 그 단계부터
    def next_stage(self) -> Stage | None:
        return next((s for s in STAGES if self.records[s].status not in FINISHED), None)

    def is_finished(self, stage: Stage) -> bool:
        return self.records[stage].status in FINISHED

    def start(self, stage: Stage) -> None:
        if stage != self.next_stage():
            raise ValueError(f"{stage.value} 단계는 지금 시작할 수 없습니다 (다음 단계: {self.next_stage()})")
        r = self.records[stage]
        r.status, r.started, r.ended, r.note = Status.RUNNING, _now(), "", ""

    def _end(self, stage: Stage, status: Status, note: str) -> None:
        r = self.records[stage]
        if r.status != Status.RUNNING:
            raise ValueError(f"{stage.value} 단계가 진행 중이 아닙니다")
        r.status, r.note, r.ended = status, note, _now()

    def complete(self, stage: Stage, note: str = "") -> None:
        self._end(stage, Status.DONE, note)

    def skip(self, stage: Stage, note: str = "") -> None:
        self._end(stage, Status.SKIPPED, note)

    def fail(self, stage: Stage, note: str) -> None:
        self._end(stage, Status.FAILED, note)

    @property
    def failed_stage(self) -> Stage | None:
        return next((s for s in STAGES if self.records[s].status == Status.FAILED), None)

    # INV-P3
    def can_publish(self, force: bool = False) -> bool:
        if not self.is_finished(Stage.COMPARE):
            return False
        return force or bool(self.gate and self.gate.get("passed"))

    @property
    def model_tag(self) -> str:
        """Ollama 모델 이름 (예: ko-toolcall-4b:v2)."""
        return f"{self.run_id.model}:{self.run_id.version}"

    def to_dict(self) -> dict:
        return {
            "run_id": str(self.run_id), "fingerprint": str(self.fingerprint) if self.fingerprint else None,
            "data_files": self.data_files,
            "stages": [{"stage": r.stage.value, "status": r.status.value, "note": r.note,
                        "started": r.started, "ended": r.ended} for r in self.records.values()],
            "kernels": self.kernels, "artifacts": self.artifacts, "metrics": self.metrics,
            "baseline": self.baseline, "gate": self.gate, "published": self.published,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TrainingRun":
        run = cls(RunId(d["run_id"]), Fingerprint(d["fingerprint"]) if d.get("fingerprint") else None,
                  dict(d.get("data_files") or {}))
        for x in d.get("stages", []):
            st = Stage(x["stage"])
            status = Status(x["status"])
            if status == Status.RUNNING:   # 진행 중에 프로세스가 끊긴 단계는 다시 한다
                status = Status.PENDING
            run.records[st] = StageRecord(st, status, x.get("note", ""), x.get("started", ""), x.get("ended", ""))
        run.kernels, run.artifacts = dict(d.get("kernels") or {}), dict(d.get("artifacts") or {})
        run.metrics, run.baseline, run.gate, run.published = d.get("metrics"), d.get("baseline", ""), d.get("gate"), d.get("published")
        return run
