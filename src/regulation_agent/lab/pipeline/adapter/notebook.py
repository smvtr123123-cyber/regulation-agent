"""실행용 Kaggle 노트북 만들기: notebooks/build_notebook.py가 만든 노트북에 실행별 값(데이터 지문, 파일 이름)을 넣는다."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..domain.run import TrainingRun

NOTEBOOKS = Path(__file__).resolve().parents[5] / "notebooks"
SOURCE = {"train": "week4_qlora_kaggle.ipynb", "merge": "week4_merge_gguf.ipynb"}
OLD_GGUF = "ko-toolcall-4b-Q4_K_M.gguf"


def build_kernel_notebook(run: TrainingRun, kind: str) -> dict:
    nb = json.loads((NOTEBOOKS / SOURCE[kind]).read_text(encoding="utf-8"))
    gguf = f"{run.run_id.model}-Q4_K_M.gguf"
    shas = {"TRAIN_SHA": run.data_files.get("train.jsonl", ""), "VAL_SHA": run.data_files.get("val.jsonl", "")}
    hits = 0
    for cell in nb["cells"]:
        src = "".join(cell["source"]) if isinstance(cell["source"], list) else cell["source"]
        for const, sha in shas.items():
            src, n = re.subn(rf'^{const} = "[0-9a-f]*"', f'{const} = "{sha}"', src, flags=re.M)
            hits += n
        src = src.replace(OLD_GGUF, gguf)
        cell["source"] = src
        if cell.get("cell_type") == "code":
            cell["outputs"], cell["execution_count"] = [], None
    if kind == "train" and hits != 2:
        raise ValueError(f"학습 노트북에서 데이터 지문 상수 2개를 찾지 못했습니다 (찾은 수 {hits})")
    nb["cells"].insert(0, {"cell_type": "markdown", "metadata": {},
                           "source": f"# {run.run_id} ({kind})\n\n학습 파이프라인(UC-08)이 만든 노트북. 데이터 지문 `{run.fingerprint}`"})
    return nb
