"""Day 1 벤치마크: Ollama 모델별 생성 속도(tok/s)와 첫 응답 지연(TTFT)을 측정한다.

실행:  uv run bench/hello_bench.py
옵션:  uv run bench/hello_bench.py --models qwen3:4b gemma4:e2b --runs 3

측정 지표
- load_s   : 모델을 GPU 메모리에 올리는 시간 (첫 실행에만 큼)
- prompt_s : 프롬프트를 읽는 시간 (prefill)
- ttft_s   : load_s + prompt_s  → 사용자가 체감하는 "첫 글자까지 걸린 시간"
- tok_s    : 초당 생성 토큰 수 (decode 속도, 메모리 대역폭에 크게 좌우됨)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import statistics
from pathlib import Path

import requests

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
PROMPT = "대한민국 공무원 여비 제도(일비, 숙박비, 식비)를 5문장으로 설명해줘."
RESULTS_DIR = Path(__file__).parent / "results"


def unload_all() -> None:
    """GPU에 올라가 있는 모든 Ollama 모델을 내린다 (keep_alive=0)."""
    loaded = requests.get("http://127.0.0.1:11434/api/ps", timeout=30).json().get("models", [])
    for m in loaded:
        requests.post(OLLAMA_URL, json={"model": m["name"], "keep_alive": 0}, timeout=60)


def run_once(model: str, prompt: str) -> dict:
    # '생각 과정(thinking)'을 끄고 측정한다 (속도 비교를 공정하게 하기 위함).
    # 주의: 최신 Ollama는 프롬프트 안의 "/no_think"를 무시하므로 API의 think 파라미터를 써야 한다.
    payload = {"model": model, "prompt": prompt, "stream": False, "think": False, "options": {"num_ctx": 4096}}
    r = requests.post(OLLAMA_URL, json=payload, timeout=600)
    if r.status_code == 400 and "think" in r.text:  # thinking을 지원하지 않는 모델
        payload.pop("think")
        r = requests.post(OLLAMA_URL, json=payload, timeout=600)
    r.raise_for_status()
    d = r.json()
    load_s = d.get("load_duration", 0) / 1e9
    prompt_s = d.get("prompt_eval_duration", 0) / 1e9
    return {
        "model": model,
        "load_s": round(load_s, 2),
        "prompt_s": round(prompt_s, 2),
        "ttft_s": round(load_s + prompt_s, 2),
        "gen_tokens": d["eval_count"],
        "tok_s": round(d["eval_count"] / (d["eval_duration"] / 1e9), 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    # qwen3:4b 는 항상 생각하는 Thinking-2507 버전이라 think=False 가 듣지 않는다 → 비교 대상으로 같이 둔다.
    ap.add_argument("--models", nargs="+", default=["qwen3:4b-instruct", "qwen3:4b", "gemma4:e2b"])
    ap.add_argument("--runs", type=int, default=3, help="모델별 반복 횟수 (첫 회는 로딩 포함)")
    args = ap.parse_args()

    rows: list[dict] = []
    for model in args.models:
        # 다른 모델이 GPU에 남아 있으면 속도가 크게 떨어진다 (실측: 44 → 25 tok/s). 측정 전에 모두 내린다.
        unload_all()
        for i in range(args.runs):
            row = run_once(model, PROMPT) | {"run": i + 1}
            rows.append(row)
            print(
                f"{model:14s} run{i + 1}  {row['tok_s']:6.1f} tok/s   "
                f"TTFT {row['ttft_s']:5.2f}s (load {row['load_s']:.2f}s)   {row['gen_tokens']} tokens"
            )

    print("\n== 요약 (첫 회 제외 평균: 로딩 영향을 빼기 위함) ==")
    for model in args.models:
        warm = [r for r in rows if r["model"] == model and r["run"] > 1] or [
            r for r in rows if r["model"] == model
        ]
        print(
            f"{model:14s} 평균 {statistics.mean(r['tok_s'] for r in warm):6.1f} tok/s   "
            f"warm TTFT {statistics.mean(r['ttft_s'] for r in warm):.2f}s"
        )

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"hello_bench_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["model", "run", "load_s", "prompt_s", "ttft_s", "gen_tokens", "tok_s"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n결과 저장: {out}")


if __name__ == "__main__":
    main()
