"""ModelRuntime 구현 (scripts/import_gguf.py 로직). 베이스 설정을 복사하되 TEMPLATE은 빼서 GGUF 내장 템플릿을 쓰게 한다."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


def _ollama(*args: str, check: bool = True) -> str:
    return subprocess.run(["ollama", *args], capture_output=True, text=True, encoding="utf-8", check=check).stdout


class OllamaRuntime:
    def __init__(self, base: str = "qwen3:4b-instruct"):
        self.base = base

    def modelfile(self, gguf: Path) -> str:
        base = re.sub(r'^TEMPLATE """.*?"""\n', "", _ollama("show", self.base, "--modelfile"), flags=re.S | re.M)
        lines = [f"FROM {gguf.resolve()}" if ln.startswith("FROM ") else ln for ln in base.splitlines()]
        if not any(ln.startswith("FROM ") for ln in lines):
            raise RuntimeError("베이스 모델 설정에서 FROM 줄을 찾지 못했습니다")
        return "\n".join(lines) + "\n"

    def register(self, gguf: Path, name: str) -> None:
        if not gguf.is_file():
            raise FileNotFoundError(gguf)
        mf = gguf.with_name("Modelfile")
        mf.write_text(self.modelfile(gguf), encoding="utf-8")
        subprocess.run(["ollama", "create", name, "-f", str(mf)], check=True, capture_output=True)

    def template_source(self, name: str) -> str:
        return "gguf" if _ollama("show", name, "--template").lstrip().startswith("{%") else "go"
