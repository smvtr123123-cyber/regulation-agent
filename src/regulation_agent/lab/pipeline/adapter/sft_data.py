"""TrainingData 구현: data/sft/train.jsonl, val.jsonl. 검사 규칙은 scripts/check_sft.py의 check()를 그대로 쓴다."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
NAMES = ("train.jsonl", "val.jsonl")


class SftData:
    def __init__(self, folder: Path = ROOT / "data" / "sft"):
        self.folder = folder

    def files(self) -> dict[str, Path]:
        return {n: self.folder / n for n in NAMES}

    def file_shas(self) -> dict[str, str]:
        return {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in self.files().items()}

    def problems(self) -> list[str]:
        missing = [str(p) for p in self.files().values() if not p.is_file()]
        if missing:
            return [f"파일 없음: {m}" for m in missing]
        spec = importlib.util.spec_from_file_location("check_sft", ROOT / "scripts" / "check_sft.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = []
        for name, p in self.files().items():
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if line.strip():
                    out += [f"{name}:{i} {e}" for e in mod.check(json.loads(line))]
        return out
