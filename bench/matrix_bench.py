"""Day 2 벤치마크: 모델 크기 × 양자화 × 문맥 길이(num_ctx)별 속도와 VRAM을 측정한다.

실행:  uv run bench/matrix_bench.py
옵션:  uv run bench/matrix_bench.py --models qwen3:1.7b qwen3:8b --ctx 2048 8192 --runs 2

측정 지표
- prompt_tokens : 실제로 읽은 프롬프트 토큰 수 (문맥을 채운 정도)
- prefill_tok_s : 프롬프트 읽는 속도 (RAG처럼 긴 문서를 넣을 때 중요)
- tok_s         : 답변 생성 속도 (decode)
- ttft_s        : 첫 글자까지 걸린 시간 (load + prefill)
- vram_mib      : nvidia-smi로 잰 GPU 메모리 사용량 (측정 시점, 바탕화면 등 다른 프로그램 포함)
- gpu_pct       : 모델이 GPU에 올라간 비율 (/api/ps). 100%가 아니면 일부가 CPU로 밀려나 느려진다.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import statistics
import subprocess
from pathlib import Path

import requests

BASE = "http://127.0.0.1:11434"
RESULTS_DIR = Path(__file__).parent / "results"

# 문맥을 채우기 위한 규정 스타일 문단 (실제 RAG에서 조항 여러 개를 넣는 상황을 흉내 낸다).
FILLER = (
    "제{n}조(여비의 구분) ① 여비는 운임, 일비, 숙박비, 식비, 이전비, 가족여비 및 준비금으로 구분한다. "
    "② 일비는 출장 중 현지 교통비와 통신비 등 여행 중에 필요한 부수 경비를 충당하기 위하여 정액으로 지급한다. "
    "③ 숙박비는 실제 숙박한 일수에 따라 상한액 범위에서 실비로 지급한다.\n"
)
QUESTION = "\n위 규정을 근거로 일비와 숙박비의 차이를 3문장으로 설명하고, 근거 조항 번호를 적어줘."


def build_prompt(target_tokens: int, run: int = 0) -> str:
    # 한국어는 대략 1문단 ≈ 110토큰. 목표 토큰의 약 75%만 채워 답변 공간을 남긴다.
    n = max(1, int(target_tokens * 0.75 / 110))
    # 맨 앞에 회차 번호를 넣어 매번 다른 프롬프트로 만든다.
    # 같은 프롬프트를 다시 보내면 Ollama가 이전 계산(KV 캐시)을 재사용해 prefill이 0초에 가깝게 나온다 (1차 측정에서 확인).
    head = f"[문서 묶음 #{run}]\n"
    return head + "".join(FILLER.format(n=i + 1) for i in range(n)) + QUESTION


def gpu_mem_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        )
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return None


def unload_all() -> None:
    for m in requests.get(f"{BASE}/api/ps", timeout=30).json().get("models", []):
        requests.post(f"{BASE}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=60)


def gpu_share(model: str) -> int | None:
    for m in requests.get(f"{BASE}/api/ps", timeout=30).json().get("models", []):
        if m["name"] == model and m.get("size"):
            return round(100 * m.get("size_vram", 0) / m["size"])
    return None


def run_once(model: str, ctx: int, prompt: str) -> dict:
    payload = {
        "model": model, "prompt": prompt, "stream": False, "think": False,
        "options": {"num_ctx": ctx, "num_predict": 200, "temperature": 0},
    }
    r = requests.post(f"{BASE}/api/generate", json=payload, timeout=1200)
    if r.status_code == 400 and "think" in r.text:
        payload.pop("think")
        r = requests.post(f"{BASE}/api/generate", json=payload, timeout=1200)
    r.raise_for_status()
    d = r.json()
    load_s = d.get("load_duration", 0) / 1e9
    prompt_s = d.get("prompt_eval_duration", 0) / 1e9
    p_tok = d.get("prompt_eval_count", 0)
    return {
        "model": model,
        "ctx": ctx,
        "prompt_tokens": p_tok,
        "prefill_tok_s": round(p_tok / prompt_s, 1) if prompt_s else None,
        "ttft_s": round(load_s + prompt_s, 2),
        "load_s": round(load_s, 2),
        "gen_tokens": d["eval_count"],
        "tok_s": round(d["eval_count"] / (d["eval_duration"] / 1e9), 1),
        "vram_mib": gpu_mem_mib(),
        "gpu_pct": gpu_share(model),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[
        "qwen3:1.7b", "qwen3:1.7b-q8_0",
        "qwen3:4b-instruct", "qwen3:4b-instruct-2507-q8_0",
        "qwen3:8b",
    ])
    ap.add_argument("--ctx", nargs="+", type=int, default=[2048, 8192])
    ap.add_argument("--runs", type=int, default=2, help="조합별 반복 횟수 (첫 회는 로딩 포함이라 요약에서 제외)")
    args = ap.parse_args()

    idle = gpu_mem_mib()
    print(f"GPU 기본 사용량(모델 없음): {idle} MiB\n")

    rows: list[dict] = []
    for model in args.models:
        for ctx in args.ctx:
            unload_all()  # 다른 모델·다른 ctx 설정이 남아 있으면 측정이 섞인다
            for i in range(args.runs):
                row = run_once(model, ctx, build_prompt(ctx, i + 1)) | {"run": i + 1}
                rows.append(row)
                print(
                    f"{model:28s} ctx {ctx:5d} run{i + 1}  "
                    f"prefill {row['prefill_tok_s'] or 0:7.1f} tok/s  gen {row['tok_s']:5.1f} tok/s  "
                    f"TTFT {row['ttft_s']:5.2f}s  VRAM {row['vram_mib']} MiB  GPU {row['gpu_pct']}%  "
                    f"({row['prompt_tokens']} prompt tok)"
                )
    unload_all()

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = f"{dt.datetime.now():%Y%m%d_%H%M%S}"
    out = RESULTS_DIR / f"matrix_bench_{stamp}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # 요약 표 (Markdown): 리포트에 바로 붙여 쓸 수 있게
    lines = [
        f"GPU 기본 사용량: {idle} MiB\n",
        "| 모델 | ctx | 프롬프트 토큰 | prefill tok/s | 생성 tok/s | warm TTFT(s) | VRAM(MiB) | GPU 적재 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model in args.models:
        for ctx in args.ctx:
            grp = [r for r in rows if r["model"] == model and r["ctx"] == ctx]
            warm = [r for r in grp if r["run"] > 1] or grp
            lines.append(
                f"| {model} | {ctx} | {grp[-1]['prompt_tokens']} | "
                f"{statistics.mean(r['prefill_tok_s'] or 0 for r in warm):.0f} | "
                f"{statistics.mean(r['tok_s'] for r in warm):.1f} | "
                f"{statistics.mean(r['ttft_s'] for r in warm):.2f} | "
                f"{max(r['vram_mib'] or 0 for r in grp)} | {grp[-1]['gpu_pct']}% |"
            )
    md = RESULTS_DIR / f"matrix_bench_{stamp}.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    print(f"\n결과 저장: {out}\n요약 표: {md}")


if __name__ == "__main__":
    main()
