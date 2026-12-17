"""4주차 학습 데이터 생성 ② — 규정 질문 (큰 모델이 만들고, 코드가 검증).

1) 조항마다 qwen3:8b에게 "직원이 물어볼 법한 질문" 2개를 만들게 한다 (조항 번호는 질문에 넣지 않게).
2) 그 질문으로 실제 검색 도구를 돌린다 → 정답 조항이 검색 결과에 없으면 버린다 (도구 결과와 정답이 어긋난 데이터 방지).
3) qwen3:8b가 검색 결과만 보고 근거를 밝혀 답한다 → 인용한 조항이 검색 결과 밖이거나 정답 조항을 인용하지 않으면 버린다.
4) 평가셋 규정 문항의 정답 조항(HOLDOUT)은 아예 학습 질문을 만들지 않고, 평가 질문과 글자가 많이 겹치는 질문은 버린다 (시험 문제 유출 방지).

큰 모델(8B)의 답을 작은 모델(4B) 학습에 쓰는 방식을 '지식 증류(distillation)'라고 한다. 비용 0원, 내 PC에서만 돈다.
출력: data/sft/search.jsonl  (중간에 꺼져도 --resume 으로 이어서)
사용: uv run python scripts/make_search_data.py [--limit 5] [--resume]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import requests

from regulation_agent.conversation.application.tool_catalog import TOOLS
from regulation_agent.conversation.domain.scope import SHORT_SYSTEM
from regulation_agent.knowledge.domain.model import base_id, parse_citations
from regulation_agent.lab.rag_answer import RegulationRAG
from regulation_agent.shared.config import OLLAMA

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/sft/search.jsonl"
TEACHER = "qwen3:8b"
SEARCH = "search_regulation"

# 평가셋(eval/agent_v1.jsonl) 규정 문항의 정답 조항은 학습 질문을 만들지 않는다
# → 학습 때 본 적 없는 조항에서도 '검색해서 근거 들어 답하기'를 하는지 측정할 수 있다
HOLDOUT = {
    "복무규정:제14조", "복무규정:제21조", "복무규정:제23조", "복무규정:별표1", "복무규정:제24조", "복무규정:제29조",
    "유연근무제 운영 지침:제5조", "법인카드 사용지침:제11조", "공무수행을 위한 국외출장 운영지침:제3조",
    "여비규정:제7조", "여비규정:제18조",
}

QGEN = """아래는 한국산업단지공단 사내 규정의 한 조항입니다.
이 조항을 읽으면 답할 수 있는, 직원이 실제로 물어볼 법한 질문 2개를 만드세요.
- 일상 말투로, 서로 다른 내용을 묻게 하세요.
- 질문에 조항 번호(제N조)나 규정 이름을 넣지 마세요.
- 이 조항만으로 답할 수 있어야 합니다.
JSON으로만 답하세요: {"questions": ["...", "..."]}

[조항]
"""


def bigrams(s: str) -> set[str]:
    s = s.replace(" ", "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


def too_close(q: str, evals: list[set[str]]) -> bool:
    b = bigrams(q)
    return any(len(b & e) / max(1, len(b | e)) > 0.45 for e in evals)


def ask_teacher(prompt: str, fmt: str | None = None) -> str:
    body = {"model": TEACHER, "stream": False, "think": False, "messages": [{"role": "user", "content": prompt}],
            "options": {"num_ctx": 4096, "temperature": 0.7, "num_predict": 300}}
    if fmt:
        body["format"] = fmt
    r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=600)
    r.raise_for_status()
    return r.json()["message"]["content"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()

    rag = RegulationRAG(k=3, mode="dense", model=TEACHER, expand=True)
    chunks = [c for c in (json.loads(x) for x in open(ROOT / "data/processed/chunks.jsonl", encoding="utf-8"))
              if c["kind"] in ("article", "appendix") and c.get("title") not in ("목적", "적용범위", "적용")
              and base_id(c["id"]) not in HOLDOUT]
    chunks = chunks[: a.limit] if a.limit else chunks
    evals = [bigrams(json.loads(x)["q"]) for x in open(ROOT / "eval/agent_v1.jsonl", encoding="utf-8") if x.strip()]

    done = set()
    if a.resume and OUT.exists():
        done = {json.loads(x)["meta"]["chunk"] for x in open(OUT, encoding="utf-8")}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    stats = {"질문": 0, "평가셋과 비슷": 0, "검색 실패": 0, "인용 불량": 0, "채택": 0}
    t0 = time.time()
    with open(OUT, "a" if a.resume else "w", encoding="utf-8") as f:
        for i, c in enumerate(chunks, 1):
            if c["id"] in done:
                continue
            try:
                qs = json.loads(ask_teacher(QGEN + c["text"][:2500], "json")).get("questions", [])[:2]
            except (json.JSONDecodeError, requests.RequestException):
                qs = []
            gold = base_id(c["id"])
            for q in qs:
                if not isinstance(q, str) or len(q) < 6:
                    continue
                stats["질문"] += 1
                if too_close(q, evals):
                    stats["평가셋과 비슷"] += 1
                    continue
                hits = rag.expand_refs(rag.searcher.search(q, k=3, mode="dense"))
                given = {base_id(h.id) for h in hits}
                if gold not in given:
                    stats["검색 실패"] += 1
                    continue
                ctx = "\n\n".join(h.text for h in hits)
                answer = rag.generate(f"[규정]\n{ctx}\n\n[질문]\n{q}")
                cites = parse_citations(answer)
                if not cites or any(x not in given for x in cites) or gold not in cites:
                    stats["인용 불량"] += 1
                    continue
                stats["채택"] += 1
                row = {"kind": "search", "meta": {"chunk": c["id"], "teacher": TEACHER}, "tools": TOOLS, "messages": [
                    {"role": "system", "content": SHORT_SYSTEM},
                    {"role": "user", "content": q},
                    {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": SEARCH, "arguments": {"query": q}}}]},
                    {"role": "tool", "name": SEARCH, "content": ctx},
                    {"role": "assistant", "content": answer},
                ]}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
            print(f"[{i}/{len(chunks)}] {c['id']} · {stats} · {time.time() - t0:.0f}초", flush=True)
    print("완료:", stats)


if __name__ == "__main__":
    main()
