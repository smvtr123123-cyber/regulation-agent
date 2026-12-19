"""RunStore 구현: runs/<실행ID>/run.json, 리포트, 이전 공개 모델 기준(hf/<모델>/release.json)."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from ..domain.metrics import EvalMetrics
from ..domain.run import TrainingRun

ROOT = Path(__file__).resolve().parents[5]


class FileRunStore:
    def __init__(self, root: Path = ROOT):
        self.root = root

    def run_dir(self, run_id: str) -> Path:
        d = self.root / "runs" / run_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def load(self, run_id: str) -> TrainingRun | None:
        p = self.root / "runs" / run_id / "run.json"
        return TrainingRun.from_dict(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None

    def save(self, run: TrainingRun) -> None:
        p = self.run_dir(str(run.run_id)) / "run.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(run.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)

    def baseline(self, model: str) -> tuple[EvalMetrics | None, str]:
        rel = self.root / "hf" / model / "release.json"
        if not rel.is_file():
            return None, ""
        info = json.loads(rel.read_text(encoding="utf-8"))
        items = json.loads((self.root / info["eval"]).read_text(encoding="utf-8"))["items"]
        return EvalMetrics.from_items(items), f"{model} {info['version']}"

    def write_report(self, run: TrainingRun, text: str) -> str:
        p = self.run_dir(str(run.run_id)) / "report.md"
        p.write_text(text, encoding="utf-8")
        copy = self.root / "bench" / "results" / f"pipeline_{run.run_id}.md"   # 커밋되는 사본
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(p, copy)
        return str(copy.relative_to(self.root)).replace("\\", "/")

    def record_release(self, run: TrainingRun, url: str) -> None:
        rel = self.root / "hf" / run.run_id.model / "release.json"
        rel.parent.mkdir(parents=True, exist_ok=True)
        rel.write_text(json.dumps({"version": run.run_id.version, "eval": run.artifacts["eval"], "url": url,
                                   "fingerprint": str(run.fingerprint), "public": bool((run.published or {}).get("public")),
                                   "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8")
