"""ModelRegistry 구현 (scripts/upload_hf.py 로직). 카드·도구 정의는 hf/<모델>/, 모델 파일은 실행 결과에서."""
from __future__ import annotations

import os
from pathlib import Path

from ..domain.run import TrainingRun

ROOT = Path(__file__).resolve().parents[5]


def upload_items(card_dir: Path, gguf: Path, adapter: Path | None, loss: Path | None) -> list[tuple[Path, str]]:
    items = [(card_dir / "README.md", "README.md"), (card_dir / "tools.json", "tools.json"), (gguf, gguf.name)]
    if loss:
        items.append((loss, "loss.png"))
    for p in sorted(adapter.iterdir()) if adapter and adapter.is_dir() else []:
        if p.is_file() and p.name != "README.md":   # peft가 자동 생성한 빈 카드는 뺀다
            items.append((p, f"lora-adapter/{p.name}"))
    missing = [str(p) for p, _ in items if not p.is_file()]
    if missing:
        raise FileNotFoundError("없는 파일: " + ", ".join(missing))
    return items


class HfRegistry:
    def __init__(self, owner: str = "smjeong88"):
        self.owner = owner

    def upload(self, run: TrainingRun, public: bool) -> str:
        from huggingface_hub import CommitOperationAdd, HfApi
        token = os.environ.get("HF_TOKEN", "").strip()
        if not token:
            raise RuntimeError(".env에 HF_TOKEN이 없습니다")
        a = run.artifacts
        items = upload_items(ROOT / "hf" / run.run_id.model, Path(a["gguf"]),
                             Path(a["adapter"]) if a.get("adapter") else None, Path(a["loss"]) if a.get("loss") else None)
        repo = f"{self.owner}/{run.run_id.model}"
        api = HfApi(token=token)
        api.create_repo(repo, repo_type="model", private=not public, exist_ok=True)
        api.update_repo_settings(repo, private=not public)
        ops = [CommitOperationAdd(path_in_repo=dest, path_or_fileobj=str(p)) for p, dest in items]
        api.create_commit(repo, operations=ops, commit_message=f"{run.run_id}: GGUF Q4_K_M + LoRA 어댑터 (데이터 {str(run.fingerprint)[:12]})")
        return f"https://huggingface.co/{repo}"
