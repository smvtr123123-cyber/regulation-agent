"""아키텍처 규칙 검사 (arch-decisions.md 1.1). 코드를 옮기거나 새로 쓸 때 레이어 규칙을 어기면 실패한다.

규칙
- domain: 표준 라이브러리와 자기 BC의 domain만 import
- application: adapter·channels·lab을 직접 import 금지 (adapter는 bootstrap에서 받는다), 다른 BC는 application만
- lab(실험 코드)은 제품 코드가 import하지 않는다
- 다른 모듈의 비공개 이름(_로 시작)을 import하지 않는다
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "src" / "regulation_agent"
BCS = ("travel", "knowledge", "ingestion", "conversation")
THIRD_PARTY_TECH = ("requests", "qdrant_client", "rank_bm25", "langgraph", "mcp", "streamlit", "olefile", "pydantic")


def module_name(path: Path) -> str:
    rel = path.relative_to(PKG.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imports(path: Path) -> list[tuple[str, list[str]]]:
    """(절대 모듈 이름, 가져온 이름들) 목록. 상대 import는 절대 이름으로 바꾼다."""
    me = module_name(path).split(".")
    pkg = me if path.name == "__init__.py" else me[:-1]
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out += [(a.name, []) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = pkg[: len(pkg) - node.level + 1] if node.level else []
            mod = ".".join(base + ([node.module] if node.module else []))
            names = [a.name for a in node.names]
            out.append((mod, names))
            if not node.module:  # from .. import bootstrap
                out += [(f"{mod}.{n}", []) for n in names]
    return out


MODULES = sorted(p for p in PKG.rglob("*.py"))


def layer_of(mod: str) -> tuple[str | None, str | None]:
    parts = mod.split(".")
    if len(parts) >= 3 and parts[1] in BCS:
        return parts[1], parts[2]
    return (parts[1] if len(parts) > 1 else None), None


@pytest.mark.parametrize("path", MODULES, ids=lambda p: module_name(p))
def test_layer_rules(path: Path):
    me = module_name(path)
    bc, layer = layer_of(me)
    for mod, names in imports(path):
        top = mod.split(".")[0]
        if layer == "domain":
            assert top not in THIRD_PARTY_TECH, f"{me}: domain이 기술 라이브러리 {mod}를 import"
            if top == "regulation_agent":
                assert mod.startswith(f"regulation_agent.{bc}.domain"), f"{me}: domain이 {mod}를 import"
        if layer == "application" and top == "regulation_agent":
            obc, olayer = layer_of(mod)
            assert olayer != "adapter", f"{me}: application이 adapter {mod}를 직접 import (bootstrap 사용)"
            assert obc not in ("channels", "lab"), f"{me}: application이 {mod}를 import"
            if obc in BCS and obc != bc:
                assert olayer == "application", f"{me}: 다른 BC의 {olayer} {mod}를 import (application만 허용)"
        if layer == "application":
            assert top not in ("requests", "qdrant_client", "streamlit", "mcp", "olefile"), f"{me}: application이 {mod}를 import"


@pytest.mark.parametrize("path", MODULES, ids=lambda p: module_name(p))
def test_product_does_not_import_lab(path: Path):
    me = module_name(path)
    if me.startswith("regulation_agent.lab"):
        return
    for mod, _ in imports(path):
        assert not mod.startswith("regulation_agent.lab"), f"{me}: 제품 코드가 실험 코드 {mod}를 import"


@pytest.mark.parametrize("path", MODULES, ids=lambda p: module_name(p))
def test_no_private_imports(path: Path):
    for mod, names in imports(path):
        if mod.startswith("regulation_agent"):
            private = [n for n in names if n.startswith("_") and n != "__future__"]
            assert not private, f"{module_name(path)}: 비공개 이름 {private}를 {mod}에서 import"
