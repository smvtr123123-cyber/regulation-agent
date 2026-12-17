"""학습 데이터 품질 검사 + 학습용/검증용 나누기.

검사
1) 계산 대화: 도구 호출 인자로 계산기를 다시 돌린 결과 == 데이터 속 도구 결과, 최종 답의 합계 == 도구 합계
2) 규정 대화: 답의 인용 조항이 모두 도구 결과(검색된 조항) 안에 있는지
3) 평가셋 유출: 평가 질문과 글자가 많이 겹치는 학습 질문이 없는지
4) 길이: 대화 길이(글자 수) 분포 → 학습 시 최대 길이(max_seq_length) 정하는 근거

출력: data/sft/train.jsonl, data/sft/val.jsonl (유형별로 5%씩 검증용)
사용: uv run python scripts/check_sft.py
"""

from __future__ import annotations

import json
import random
import re
import statistics
from collections import Counter
from pathlib import Path

from regulation_agent.conversation.application.tool_executor import run_tool
from regulation_agent.knowledge.domain.model import article_ids_in_text, invalid_citations, parse_citations

ROOT = Path(__file__).resolve().parents[1]
SFT = ROOT / "data/sft"
TOTAL = re.compile(r"총 ([\d,]+원)")


# 8B가 만든 규정 질문 중 걸러낼 것
META_Q = ("이 조항", "본 조항", "해당 조항", "이 규정", "이 지침", "위 조항")  # 조항을 보고 만든 티가 나는 질문
MONEY_CHUNKS = ("여비규정:별표1", "여비규정:별표2", "여비규정:별표3", "여비규정:별표4", "여비규정:제16조", "여비규정:제19조")


def drop_reason(row: dict) -> str | None:
    if row["kind"] != "search":
        return None
    q, a = row["messages"][1]["content"], row["messages"][4]["content"]
    if any(x in q for x in META_Q):
        return "조항을 가리키는 질문"
    if "얼마" in q and row["meta"]["chunk"].split("#")[0] in MONEY_CHUNKS:
        return "국내 여비 금액 질문(계산기 몫)"
    if "확인할 수 없" in a:
        return "거절성 답변"
    return None


def bigrams(s: str) -> set[str]:
    s = s.replace(" ", "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


def check(row: dict) -> list[str]:
    errs = []
    msgs = row["messages"]
    for i, m in enumerate(msgs):
        if m["role"] != "assistant" or not m.get("tool_calls"):
            continue
        fn = m["tool_calls"][0]["function"]
        tool_msg, answer = msgs[i + 1], msgs[i + 2]
        if fn["name"] == "calculate_travel_expense":
            again = run_tool(fn["name"], fn["arguments"])
            if again != tool_msg["content"]:
                errs.append("계산기 재실행 결과 불일치")
            want = re.search(r"합계: ([\d,]+원)", again).group(1)
            got = TOTAL.search(answer["content"])
            if not got or got.group(1) != want:
                errs.append(f"답 합계 불일치 {want} / {got and got.group(1)}")
        else:
            bad = invalid_citations(parse_citations(answer["content"]), article_ids_in_text(tool_msg["content"]))
            if bad:
                errs.append(f"검색 결과 밖 인용 {bad}")
    return errs


def main() -> None:
    rows = []
    for name in ("calc.jsonl", "search.jsonl"):
        p = SFT / name
        if p.exists():
            rows += [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    dropped = Counter()
    kept = []
    for r in rows:
        why = drop_reason(r)
        if why:
            dropped[why] += 1
        else:
            kept.append(r)
    rows = kept
    print("걸러낸 규정 질문:", dict(dropped) or "없음")
    evals = [(json.loads(x)["id"], bigrams(json.loads(x)["q"]))
             for x in (ROOT / "eval/agent_v1.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]

    bad, leaks, lengths = 0, [], []
    for r in rows:
        errs = check(r)
        if errs:
            bad += 1
            print("오류:", r["kind"], r["messages"][1]["content"][:40], errs)
        for m in r["messages"]:
            if m["role"] == "user":
                b = bigrams(m["content"])
                for eid, e in evals:
                    j = len(b & e) / max(1, len(b | e))
                    if j > 0.45:
                        leaks.append((eid, round(j, 2), m["content"][:50]))
        lengths.append(sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls", ""), ensure_ascii=False))
                           for m in r["messages"]))

    kinds = Counter(r["kind"] for r in rows)
    print(f"\n전체 {len(rows)}개 · 유형 {dict(kinds)}")
    print(f"검사 오류 {bad}개 · 평가셋과 비슷한 질문 {len(leaks)}개")
    for x in leaks[:10]:
        print("  유사:", x)
    q = statistics.quantiles(lengths, n=20)
    print(f"대화 글자 수: 중앙값 {statistics.median(lengths):.0f}, 95% {q[-1]:.0f}, 최대 {max(lengths)} "
          f"(도구 설명·시스템 프롬프트 약 1,500자 별도)")

    random.seed(0)
    train, val = [], []
    for k in kinds:
        group = [r for r in rows if r["kind"] == k]
        random.shuffle(group)
        n_val = max(2, round(len(group) * 0.05))
        val += group[:n_val]
        train += group[n_val:]
    random.shuffle(train)
    for name, data in (("train.jsonl", train), ("val.jsonl", val)):
        with open(SFT / name, "w", encoding="utf-8") as f:
            for r in data:
                f.write(json.dumps({"messages": r["messages"], "tools": r["tools"], "kind": r["kind"]}, ensure_ascii=False) + "\n")
    print(f"학습 {len(train)}개 / 검증 {len(val)}개 → {SFT}")
    if bad or leaks:
        raise SystemExit("검사 실패: 위 항목을 고친 뒤 다시 실행하세요.")


if __name__ == "__main__":
    main()
