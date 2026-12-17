"""2주차 RAG 평가: 규정 없이 답할 때(none)와 RAG로 답할 때(rag)를 골든셋 38문항으로 비교한다.

자동 지표 (코드로 계산)
- 정답 조항 인용: 답변의 "근거:"에 골든셋 정답 조항이 들어 있는 비율
- 지어낸 인용:   넣어 주지 않은 조항을 인용한 답변 비율 (none 조건은 넣어 준 조항이 없으므로 인용이 곧 지어낸 것)
- 답변 거절:     "확인할 수 없습니다"로 답한 비율

LLM 심판 (qwen3:8b)
- 1주차의 키워드 채점은 "숫자가 들어 있나"만 봐서 지어낸 답도 정답 처리되는 허점이 있었다.
- 이번에는 더 큰 모델에게 [질문, 기대 답변, 모델 답변]을 주고 0~2점으로 채점하게 한다.
  2 = 핵심 사실이 모두 맞음, 1 = 일부만 맞음, 0 = 틀림·누락·거절
- 심판도 틀릴 수 있으므로, 결과 파일의 채점 이유를 사람이 일부 검토해 심판의 신뢰도를 확인한다.

실행:  python bench/rag_bench.py            (생성 → 채점 순서. 같은 GPU를 쓰므로 모델을 번갈아 올리지 않게 단계별로 실행)
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from regulation_agent.lab.rag_answer import RegulationRAG  # noqa: E402
from regulation_agent.shared.config import OLLAMA  # noqa: E402

GOLD = ROOT / "eval" / "retrieval_v0.jsonl"
RESULTS = Path(__file__).parent / "results"
JUDGE = "qwen3:8b"
REFUSAL = "확인할 수 없습니다"

JUDGE_PROMPT = """당신은 사내 규정 Q&A의 채점자입니다. [기대 답변]을 정답 기준으로 [모델 답변]을 채점하세요.
- 2점: 질문에 대한 핵심 사실(금액·기간·가능 여부 등)이 기대 답변과 모두 일치
- 1점: 핵심 사실 중 일부만 맞거나, 맞지만 중요한 조건을 빠뜨림
- 0점: 핵심 사실이 틀림, 답이 없음, 또는 "확인할 수 없다"고 거절함
근거 조항 표기 방식은 채점하지 마세요. 반드시 JSON으로만 답하세요: {{"score": 0|1|2, "reason": "한 문장"}}

[질문] {q}
[기대 답변] {ref}
[모델 답변] {ans}"""


def unload(model: str) -> None:
    requests.post(f"{OLLAMA}/api/generate", json={"model": model, "keep_alive": 0}, timeout=60)


def judge(q: str, ref: str, ans: str) -> tuple[int, str]:
    r = requests.post(f"{OLLAMA}/api/chat", json={
        "model": JUDGE, "stream": False, "think": False, "format": "json",
        "messages": [{"role": "user", "content": JUDGE_PROMPT.format(q=q, ref=ref, ans=ans)}],
        "options": {"num_ctx": 4096, "temperature": 0},
    }, timeout=600)
    r.raise_for_status()
    try:
        d = json.loads(r.json()["message"]["content"])
        return int(d["score"]), str(d.get("reason", ""))
    except (ValueError, KeyError, TypeError):
        return -1, "심판 응답 해석 실패"


def main() -> None:
    items = [json.loads(ln) for ln in GOLD.read_text(encoding="utf-8").splitlines() if ln.strip()]
    rag = RegulationRAG(k=3, mode="dense", expand=True)
    rows: list[dict] = []

    # 1단계: 답변 생성 (qwen3:4b-instruct)
    for mode in ("none", "rag"):
        for it in items:
            r = rag.ask(it["q"], use_context=(mode == "rag"))
            gold = {g.split("#")[0] for g in it["gold"]}
            rows.append({
                "mode": mode, "id": it["id"], "q": it["q"], "ref": it["answer"],
                "retrieved": " ".join(h.id for h in r.hits),
                "retrieval_hit": int(any(h.id in it["gold"] for h in r.hits)) if mode == "rag" else None,
                "gold_cited": int(bool(gold & set(r.citations))),
                "invalid_cite": int(bool(r.invalid_citations)),
                "refused": int(REFUSAL in r.answer),
                "sec": round(r.seconds, 1), "answer": r.answer,
            })
            print(f"{mode:4s} {it['id']} 인용={r.citations} 지어낸인용={r.invalid_citations} {r.seconds:.1f}s", flush=True)
    unload(rag.model)

    # 2단계: LLM 심판 채점 (qwen3:8b)
    for row in rows:
        row["judge"], row["judge_reason"] = judge(row["q"], row["ref"], row["answer"])
        print(f"채점 {row['mode']:4s} {row['id']} → {row['judge']}  {row['judge_reason'][:50]}", flush=True)
    unload(JUDGE)

    RESULTS.mkdir(exist_ok=True)
    stamp = f"{dt.datetime.now():%Y%m%d_%H%M%S}"
    with (RESULTS / f"rag_{stamp}.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    def pct(vals):
        vals = [v for v in vals if v is not None]
        return f"{statistics.mean(vals):.0%}" if vals else "-"

    lines = [
        f"골든셋 {GOLD.name} ({len(items)}문항), 답변 모델 {rag.model}, 검색 bge-m3 상위 3개 + 별표 참조 확장, 심판 {JUDGE}\n",
        "| 조건 | 검색 적중 | 심판 2점(정답) | 심판 평균(0~2) | 정답 조항 인용 | 지어낸 인용 | 거절 | 평균 응답(초) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    names = {"none": "규정 없이", "rag": "RAG"}
    for mode in ("none", "rag"):
        g = [r for r in rows if r["mode"] == mode]
        scored = [r["judge"] for r in g if r["judge"] >= 0]
        lines.append(
            f"| {names[mode]} | {pct(r['retrieval_hit'] for r in g)} | {sum(1 for s in scored if s == 2) / len(g):.0%} | "
            f"{statistics.mean(scored):.2f} | {pct(r['gold_cited'] for r in g)} | {pct(r['invalid_cite'] for r in g)} | "
            f"{pct(r['refused'] for r in g)} | {statistics.mean(r['sec'] for r in g):.1f} |"
        )
    lines += ["", "### RAG에서 심판 2점이 아닌 답변"]
    for r in rows:
        if r["mode"] == "rag" and r["judge"] != 2:
            lines.append(f"- {r['id']} ({r['judge']}점) {r['q']} / 검색 {r['retrieved']} / 이유: {r['judge_reason']}")
    report = "\n".join(lines)
    (RESULTS / f"rag_{stamp}.md").write_text(report + "\n", encoding="utf-8")
    print("\n" + report + f"\n\n답변 원문: {RESULTS / f'rag_{stamp}.csv'}")


if __name__ == "__main__":
    t = time.time()
    main()
    print(f"총 {time.time() - t:.0f}초")
