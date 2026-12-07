"""Day 3 벤치마크: 모델별 답변 품질을 비교한다.

두 가지 조건으로 같은 질문을 던진다.
- closed : 규정 본문 없이 질문만 (모델이 원래 알고 있는 지식)
- context: 정답 조항 + 관련 없는 조항 2개를 함께 넣고 질문 (2주차 RAG 상황을 미리 흉내)

자동 채점 (키워드 기반이라 대략적인 지표다. 답변 원문은 별도 파일에 저장해 사람이 확인한다)
- fact   : 정답 핵심 사실(숫자·용어)을 몇 % 포함했는가
- cite   : 정답 조항 번호(예: 제18조)를 밝혔는가
- abstain: 규정에 없는 질문(함정)에 "없다/확인할 수 없다"고 답했는가
- clean  : 한자·영어 문장 섞임 없이 한국어로 답했는가

실행:  python bench/quality_bench.py
중단 후 이어서:  python bench/quality_bench.py --resume bench/results/quality_YYYYMMDD_HHMMSS.csv
옵션:  python bench/quality_bench.py --models qwen3:1.7b qwen3:8b --modes context
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
import statistics
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
LAW_DIR = ROOT / "data" / "raw" / "law"
QA = ROOT / "eval" / "qa_v0.jsonl"
RESULTS_DIR = Path(__file__).parent / "results"
CHAT = "http://127.0.0.1:11434/api/chat"

SYSTEM = (
    "당신은 대한민국 공무원의 출장·복무 규정을 안내하는 도우미입니다. "
    "반드시 한국어로 3~5문장 이내로 답하고, 근거가 되는 조항 번호(예: 제16조)를 밝히세요. "
    "규정에 근거가 없거나 확인할 수 없는 내용은 지어내지 말고 '규정에서 확인할 수 없습니다'라고 답하세요."
)
ABSTAIN = ["확인할 수 없", "명시되어 있지 않", "규정되어 있지 않", "규정하고 있지 않", "찾을 수 없",
           "포함되어 있지 않", "근거가 없", "해당하지 않", "언급되어 있지 않", "없습니다"]


def load_articles(law: str) -> dict[str, str]:
    text = (LAW_DIR / f"{law}.txt").read_text(encoding="utf-8")
    body = re.split(r"\n부\s*칙", text)[0]  # 부칙(시행일·경과조치)은 제외
    arts: dict[str, str] = {}
    for part in re.split(r"\n(?=제\d+조(?:의\d+)?\()", body):
        m = re.match(r"(제\d+조(?:의\d+)?)\(", part)
        if m and m.group(1) not in arts:
            arts[m.group(1)] = re.sub(r"\s*\n\s*", " ", part).strip()
    return arts


def ask(model: str, user: str) -> tuple[str, float]:
    payload = {
        "model": model, "stream": False, "think": False,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "options": {"num_ctx": 8192, "num_predict": 400, "temperature": 0},
    }
    t = time.time()
    r = requests.post(CHAT, json=payload, timeout=600)
    if r.status_code == 400 and "think" in r.text:
        payload.pop("think")
        r = requests.post(CHAT, json=payload, timeout=600)
    r.raise_for_status()
    return r.json()["message"]["content"].strip(), time.time() - t


def score(item: dict, answer: str) -> dict:
    a = answer.replace(" ", "")
    hits = [any(v.replace(" ", "") in a for v in alts) for alts in item["facts"]]
    cite = any(art in a for art in item["arts"])
    cjk = len(re.findall(r"[一-鿿]", answer))  # 한자 섞임
    eng_words = len(re.findall(r"\b[A-Za-z]{4,}\b", answer))  # 영어 단어 섞임
    return {
        "fact": round(sum(hits) / len(hits), 2) if hits else None,
        "cite": int(cite),
        "abstain": int(any(k.replace(" ", "") in a for k in ABSTAIN)) if item.get("unanswerable") else None,
        "clean": int(cjk == 0 and eng_words <= 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[
        "qwen3:1.7b", "qwen3:1.7b-q8_0",
        "qwen3:4b-instruct", "qwen3:4b-instruct-2507-q8_0",
        "qwen3:8b",
    ])
    ap.add_argument("--modes", nargs="+", default=["closed", "context"])
    ap.add_argument("--resume", type=Path, help="이전 결과 CSV를 이어서 채운다 (PC를 껐다 켠 경우)")
    args = ap.parse_args()

    items = [json.loads(ln) for ln in QA.read_text(encoding="utf-8").splitlines() if ln.strip()]
    laws = {it["law"]: load_articles(it["law"]) for it in items}
    rng = random.Random(42)  # 모든 모델이 같은 방해 조항을 받도록 고정

    prompts: dict[tuple[str, str], str] = {}
    for it in items:
        arts = laws[it["law"]]
        prompts[(it["id"], "closed")] = it["q"]
        # 방해 조항은 2,000자 이하만 고른다 (너무 긴 조항이 섞이면 문맥 한도를 넘어 400 오류가 났음)
        others = [k for k in arts if k not in it["arts"] and len(arts[k]) <= 2000]
        picked = it["arts"] + rng.sample(others, 2)
        rng.shuffle(picked)
        ctx = "\n\n".join(f"[{it['law']} {k}]\n{arts[k]}" for k in picked)
        prompts[(it["id"], "context")] = f"다음은 관련 규정입니다.\n\n{ctx}\n\n질문: {it['q']}"

    RESULTS_DIR.mkdir(exist_ok=True)
    out = args.resume or RESULTS_DIR / f"quality_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    fields = ["model", "mode", "id", "sec", "fact", "cite", "abstain", "clean", "answer"]
    rows: list[dict] = []
    if out.exists():
        with out.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                for k in ("fact", "sec"):
                    r[k] = float(r[k]) if r[k] not in ("", "None") else None
                for k in ("cite", "abstain", "clean"):
                    r[k] = int(r[k]) if r[k] not in ("", "None") else None
                rows.append(r)
        print(f"이어서 실행: 이미 {len(rows)}개 완료 ({out.name})", flush=True)
    done = {(r["model"], r["mode"], r["id"]) for r in rows}
    new_file = not out.exists()
    f = out.open("a", newline="", encoding="utf-8-sig")
    w = csv.DictWriter(f, fieldnames=fields)
    if new_file:
        w.writeheader()

    for model in args.models:
        todo = [(m, it) for m in args.modes for it in items if (model, m, it["id"]) not in done]
        if not todo:
            continue
        requests.post("http://127.0.0.1:11434/api/generate", json={"model": model, "keep_alive": "10m"}, timeout=300)
        for mode, it in todo:
            ans, sec = ask(model, prompts[(it["id"], mode)])
            row = {"model": model, "mode": mode, "id": it["id"], "sec": round(sec, 1)} | score(it, ans) | {"answer": ans}
            rows.append(row)
            w.writerow(row)
            f.flush()  # 한 답변마다 바로 저장 → 중간에 꺼져도 --resume으로 이어서 할 수 있다
            print(f"{model:28s} {mode:7s} {it['id']}  fact={row['fact']}  cite={row['cite']}  "
                  f"abstain={row['abstain']}  clean={row['clean']}  {sec:4.1f}s", flush=True)
        requests.post("http://127.0.0.1:11434/api/generate", json={"model": model, "keep_alive": 0}, timeout=60)
    f.close()
    stamp = out.stem.removeprefix("quality_")

    def avg(vals):
        vals = [v for v in vals if v is not None]
        return statistics.mean(vals) if vals else float("nan")

    lines = [
        f"평가셋: {QA.name} ({len(items)}문항, 함정 {sum(1 for i in items if i.get('unanswerable'))}개)\n",
        "| 모델 | 조건 | 사실 정확도 | 조항 인용 | 함정 거절 | 한국어 깔끔 | 평균 응답(초) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for model in args.models:
        for mode in args.modes:
            g = [r for r in rows if r["model"] == model and r["mode"] == mode]
            lines.append(
                f"| {model} | {mode} | {avg(r['fact'] for r in g):.0%} | {avg(r['cite'] for r in g if r['fact'] is not None):.0%} | "
                f"{avg(r['abstain'] for r in g):.0%} | {avg(r['clean'] for r in g):.0%} | {avg(r['sec'] for r in g):.1f} |"
            )
    (RESULTS_DIR / f"quality_{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    print(f"\n답변 원문: {RESULTS_DIR / f'quality_{stamp}.csv'}")


if __name__ == "__main__":
    main()
