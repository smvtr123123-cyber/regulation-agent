"""학습한 모델을 Hugging Face 모델 저장소에 올린다 (5주차).

올리는 것: 모델 카드(README), tools.json, template, 손실 그래프, GGUF, LoRA 어댑터.
올리지 않는 것: 학습 데이터, 규정 원문 (재배포 금지).

토큰은 .env의 HF_TOKEN(쓰기 권한)에서 읽는다. 채팅·커밋에 토큰을 넣지 않는다.

    uv run python scripts/upload_hf.py --dry-run          # 올릴 파일만 확인
    uv run python scripts/upload_hf.py                    # 비공개 저장소로 업로드
    uv run python scripts/upload_hf.py --card-only        # 카드·도구·템플릿만 올린다 (공개 여부는 그대로)
    uv run python scripts/upload_hf.py --public           # 공개 저장소로 업로드(또는 공개로 전환)
"""
from __future__ import annotations

import argparse
import os
import pathlib

from dotenv import load_dotenv
from huggingface_hub import CommitOperationAdd, HfApi

ROOT = pathlib.Path(__file__).resolve().parents[1]
CARD_DIR = ROOT / "hf" / "ko-toolcall-4b"          # 커밋되는 카드·도구 정의
MODELS = ROOT / "models"                           # git 제외: Kaggle에서 받은 결과물


def files_to_upload() -> list[tuple[pathlib.Path, str]]:
    """(로컬 경로, 저장소 안 경로) 목록. 하나라도 없으면 중단한다."""
    items = [
        (CARD_DIR / "README.md", "README.md"),
        (CARD_DIR / "tools.json", "tools.json"),
        (CARD_DIR / "template", "template"),        # Ollama 대화 형식 (Go 템플릿, 끝에 줄바꿈을 두지 않는다)
        (MODELS / "loss.png", "loss.png"),
        (MODELS / "ko-toolcall-4b-Q4_K_M.gguf", "ko-toolcall-4b-Q4_K_M.gguf"),
    ]
    adapter = MODELS / "lora-adapter"
    for p in sorted(adapter.iterdir()) if adapter.is_dir() else []:
        if p.is_file() and p.name != "README.md":   # peft가 자동 생성한 빈 카드는 뺀다
            items.append((p, f"lora-adapter/{p.name}"))
    missing = [str(p) for p, _ in items if not p.is_file()]
    if missing or not adapter.is_dir():
        raise SystemExit("없는 파일: " + ", ".join(missing or [str(adapter)]))
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="smjeong88/ko-toolcall-4b")
    ap.add_argument("--public", action="store_true", help="공개 저장소로 (기본은 비공개)")
    ap.add_argument("--card-only", action="store_true", help="모델 파일 없이 카드·도구·템플릿만")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    items = files_to_upload()
    if a.card_only:
        items = [(p, dest) for p, dest in items if p.parent == CARD_DIR]
    total = sum(p.stat().st_size for p, _ in items)
    for p, dest in items:
        print(f"  {p.stat().st_size / 2**20:9.1f} MB  {dest}")
    print(f"합계 {total / 2**30:.2f} GB → {a.repo} ({'공개 여부 그대로' if a.card_only else '공개' if a.public else '비공개'})")
    if a.dry_run:
        return

    load_dotenv(ROOT / ".env")
    token = os.environ.get("HF_TOKEN", "").strip()
    if not token:
        raise SystemExit(".env에 HF_TOKEN이 없습니다")
    api = HfApi(token=token)
    if not a.card_only:
        api.create_repo(a.repo, repo_type="model", private=not a.public, exist_ok=True)
        api.update_repo_settings(a.repo, private=not a.public)
    ops = [CommitOperationAdd(path_in_repo=dest, path_or_fileobj=str(p)) for p, dest in items]
    for op in ops:
        if op.path_in_repo == "template":
            # 작은 일반 파일은 Hugging Face가 직접 내려 줘서 ollama pull 이 "no Location header" 로 실패한다 (2026-12-24).
            # LFS 로 두면 모델 파일처럼 CDN 으로 넘겨줘서 받을 수 있다. 공개 인자가 없어 내부 값을 쓴다.
            op._upload_mode = "lfs"
    info = api.create_commit(a.repo, operations=ops, commit_message="Ollama 대화 형식(template) 추가, 사용법 수정" if a.card_only
                             else "ko-toolcall-4b: GGUF Q4_K_M + LoRA 어댑터 + 모델 카드")
    print("업로드 완료:", info.commit_url)
    print("모델 페이지: https://huggingface.co/" + a.repo)


if __name__ == "__main__":
    main()
