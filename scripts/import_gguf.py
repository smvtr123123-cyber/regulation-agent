"""Kaggle에서 받은 GGUF 파일을 Ollama 모델로 등록한다.

채팅 템플릿(도구 호출 형식)과 파라미터는 베이스 모델(qwen3:4b-instruct) 설정을 그대로 쓰고,
가중치 파일(FROM)만 학습한 GGUF로 바꾼다. 학습 데이터도 같은 Qwen 형식이라 템플릿이 맞는다.

사용: uv run python scripts/import_gguf.py models/ko-toolcall-4b-Q4_K_M.gguf ko-toolcall-4b
"""
import argparse
import pathlib
import subprocess


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gguf", type=pathlib.Path)
    ap.add_argument("name")
    ap.add_argument("--base", default="qwen3:4b-instruct")
    a = ap.parse_args()

    gguf = a.gguf.resolve()
    if not gguf.exists():
        raise SystemExit(f"파일이 없습니다: {gguf}")
    base = subprocess.run(["ollama", "show", a.base, "--modelfile"], capture_output=True,
                          text=True, encoding="utf-8", check=True).stdout
    lines = [f"FROM {gguf}" if ln.startswith("FROM ") else ln for ln in base.splitlines()]
    if not any(ln.startswith("FROM ") for ln in lines):
        raise SystemExit("베이스 모델 설정에서 FROM 줄을 찾지 못했습니다")
    modelfile = gguf.with_name("Modelfile")
    modelfile.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["ollama", "create", a.name, "-f", str(modelfile)], check=True)
    print(f"\n등록 완료: {a.name}\n평가: uv run python bench/agent_eval.py --model {a.name} --prompt short")


if __name__ == "__main__":
    main()
