"""학습 파이프라인(lab/pipeline) 레이어 규칙 (arch-decisions.md 1.6): domain은 표준 라이브러리만, application은 adapter 금지."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

PIPE = Path(__file__).resolve().parents[1] / "src/regulation_agent/lab/pipeline"
FORBIDDEN_IN_DOMAIN = ("subprocess", "requests", "kaggle", "huggingface_hub", "dotenv", "shutil", "os")


def imported(path: Path) -> list[tuple[str, int]]:
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out += [(a.name, 0) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out.append((n.module or "", n.level))
    return out


@pytest.mark.parametrize("path", sorted((PIPE / "domain").glob("*.py")), ids=lambda p: p.name)
def test_domain_uses_stdlib_only(path):
    for mod, level in imported(path):
        assert level <= 1, f"{path.name}: domain 밖({mod})을 import"
        assert mod.split(".")[0] not in FORBIDDEN_IN_DOMAIN, f"{path.name}: domain이 {mod}를 import"


@pytest.mark.parametrize("path", sorted((PIPE / "application").glob("*.py")), ids=lambda p: p.name)
def test_application_does_not_import_adapter(path):
    for mod, _ in imported(path):
        assert "adapter" not in mod.split("."), f"{path.name}: application이 adapter {mod}를 import"
        assert mod.split(".")[0] not in ("subprocess", "kaggle", "huggingface_hub"), f"{path.name}: {mod}"
