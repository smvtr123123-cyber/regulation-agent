"""TrainingPlatform 구현: 공식 kaggle CLI(1.8 이상, .env의 KAGGLE_API_TOKEN)를 별도 프로세스로 부른다 (ADR-021).

- 데이터셋: <owner>/regulation-agent-sft (항상 비공개). 지문은 데이터셋 안 fingerprint.txt와 버전 메모에 남긴다.
- 노트북: <owner>/<실행ID>-train (GPU T4), 합치기는 <실행ID>-merge (CPU, 학습 노트북 출력을 입력으로).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from ..domain.run import TrainingRun
from .notebook import build_kernel_notebook

ROOT = Path(__file__).resolve().parents[5]
STATUS = {"COMPLETE": "complete", "ERROR": "error", "CANCEL_REQUESTED": "error", "CANCEL_ACKNOWLEDGED": "error",
          "RUNNING": "running", "QUEUED": "queued"}


class KaggleCli:
    def __init__(self, owner: str = "smjeong88", dataset: str = "regulation-agent-sft", work: Path | None = None):
        self.owner, self.dataset = owner, f"{owner}/{dataset}"
        self.work = work or ROOT / "runs" / "_kaggle"
        exe = shutil.which("kaggle", path=str(Path(sys.executable).parent)) or shutil.which("kaggle")
        if not exe:
            raise RuntimeError("kaggle CLI가 없습니다: uv sync 로 개발 의존성을 설치하세요")
        self.exe = exe
        if not os.environ.get("KAGGLE_API_TOKEN"):
            raise RuntimeError(".env에 KAGGLE_API_TOKEN이 없습니다")

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        p = subprocess.run([self.exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        if check and p.returncode != 0:
            raise RuntimeError(f"kaggle {args[0]} {args[1] if len(args) > 1 else ''} 실패: {(p.stderr or p.stdout).strip()[-400:]}")
        return p

    # --- 할당량 ---
    def quota(self) -> tuple[float, str]:
        out = self._run("quota").stdout
        m = re.search(r"^GPU\s+([\d.]+)h\s+([\d.]+)h\s+([\d.]+)h\s+(\S+)", out, re.M)
        if not m:
            raise RuntimeError("kaggle quota 출력에서 GPU 줄을 찾지 못했습니다")
        return float(m.group(2)), m.group(4)

    # --- 데이터셋 ---
    def dataset_fingerprint(self) -> str | None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._run("datasets", "download", self.dataset, "-f", "fingerprint.txt", "-p", tmp, "--force", check=False)
            if p.returncode != 0:
                return None
            for f in Path(tmp).iterdir():
                if f.suffix == ".zip":
                    with zipfile.ZipFile(f) as z:
                        return z.read("fingerprint.txt").decode().strip()
                if f.name == "fingerprint.txt":
                    return f.read_text(encoding="utf-8").strip()
        return None

    def upload_dataset(self, files: dict[str, Path], fingerprint: str) -> str:
        folder = self.work / "dataset"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for name, src in files.items():
            shutil.copy(src, folder / name)
        (folder / "fingerprint.txt").write_text(fingerprint + "\n", encoding="utf-8")
        meta = {"title": self.dataset.split("/")[1], "id": self.dataset, "licenses": [{"name": "other"}]}
        (folder / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        exists = self._run("datasets", "files", self.dataset, check=False).returncode == 0
        if exists:
            self._run("datasets", "version", "-p", str(folder), "-m", f"sha256 {fingerprint}", "-q")
            return f"{self.dataset} 새 버전 (비공개)"
        self._run("datasets", "create", "-p", str(folder), "-q")   # -u 를 주지 않으면 비공개
        return f"{self.dataset} 새로 만듦 (비공개)"

    # --- 노트북 ---
    def kernel_ref(self, run: TrainingRun, kind: str) -> str:
        return f"{self.owner}/{run.run_id}-{kind}"

    def push_kernel(self, run: TrainingRun, kind: str) -> str:
        ref = self.kernel_ref(run, kind)
        folder = self.work / str(run.run_id) / kind
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        nb = build_kernel_notebook(run, kind)
        (folder / "notebook.ipynb").write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
        meta = {"id": ref, "title": ref.split("/")[1], "code_file": "notebook.ipynb", "language": "python",
                "kernel_type": "notebook", "is_private": True, "enable_gpu": kind == "train", "enable_internet": True,
                "dataset_sources": [self.dataset] if kind == "train" else [],
                "kernel_sources": [self.kernel_ref(run, "train")] if kind == "merge" else [], "competition_sources": []}
        (folder / "kernel-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        args = ["kernels", "push", "-p", str(folder)] + (["--accelerator", "NvidiaTeslaT4"] if kind == "train" else [])
        self._run(*args)
        return ref

    def kernel_status(self, ref: str) -> str:
        out = self._run("kernels", "status", ref).stdout
        m = re.search(r"KernelWorkerStatus\.(\w+)", out)
        return STATUS.get(m.group(1), "running") if m else "running"

    def kernel_log(self, ref: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            self._run("kernels", "output", ref, "-p", tmp, "--file-pattern", r".*\.log$", "-o", "-q", check=False)
            logs = list(Path(tmp).rglob("*.log"))
            return logs[0].read_text(encoding="utf-8", errors="replace")[-20000:] if logs else ""

    def download_output(self, ref: str, dest: Path) -> dict[str, Path]:
        dest.mkdir(parents=True, exist_ok=True)
        self._run("kernels", "output", ref, "-p", str(dest), "-o", "-q")
        return classify_outputs(dest)


def classify_outputs(dest: Path) -> dict[str, Path]:
    """내려받은 폴더에서 단계 사이 계약 파일을 찾는다. GGUF는 머리글(GGUF)까지 확인."""
    found: dict[str, Path] = {}
    for g in sorted(dest.rglob("*.gguf")):
        with g.open("rb") as f:
            if f.read(4) == b"GGUF":
                found["gguf"] = g
    for cfg in dest.rglob("lora-adapter/adapter_config.json"):
        found["adapter"] = cfg.parent
    for key, name in (("report", "train_report.json"), ("loss", "loss.png")):
        hits = list(dest.rglob(name))
        if hits:
            found[key] = hits[0]
    return found
