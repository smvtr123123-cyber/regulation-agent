"""Kaggle에서 받은 GGUF 파일을 Ollama 모델로 등록한다.

파라미터(stop, temperature 등)는 베이스 모델(qwen3:4b-instruct) 설정을 그대로 쓰고,
가중치 파일(FROM)만 학습한 GGUF로 바꾼다.

채팅 템플릿은 복사하지 않는다(TEMPLATE 블록 제거). 그러면 Ollama가 GGUF 안에 들어 있는
학습 때와 같은 템플릿(gguf_chat_template)을 쓴다. 베이스 모델도 이 방식으로 돈다.
베이스의 Go 템플릿을 복사했더니 도구 설명이 학습 때와 다른 모양으로 들어가
계산기 필수 인자(same_day, grade)를 24건 중 18건 빠뜨렸다 (2026-12-18).

사용: uv run python scripts/import_gguf.py models/ko-toolcall-4b-Q4_K_M.gguf ko-toolcall-4b
"""
import argparse
import pathlib
import re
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
    base = re.sub(r'^TEMPLATE """.*?"""\n', "", base, flags=re.S | re.M)   # GGUF 내장 템플릿을 쓰게 한다
    lines = [f"FROM {gguf}" if ln.startswith("FROM ") else ln for ln in base.splitlines()]
    if not any(ln.startswith("FROM ") for ln in lines):
        raise SystemExit("베이스 모델 설정에서 FROM 줄을 찾지 못했습니다")
    modelfile = gguf.with_name("Modelfile")
    modelfile.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["ollama", "create", a.name, "-f", str(modelfile)], check=True)
    show = subprocess.run(["ollama", "show", a.name, "--template"], capture_output=True, text=True, encoding="utf-8").stdout
    if not show.lstrip().startswith("{%"):
        raise SystemExit("GGUF 내장 템플릿이 적용되지 않았습니다 (ollama show --template 확인)")
    print(f"\n등록 완료: {a.name}\n평가: uv run python bench/agent_eval.py --model {a.name} --prompt short")


if __name__ == "__main__":
    main()
