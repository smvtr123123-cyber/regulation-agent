"""답변 금액 검사 규칙 (BC-3 · domain, UC-05, ADR-008)."""

from __future__ import annotations

import re

MAX_FIX = 1  # 금액 불일치 시 다시 쓰게 하는 횟수
TOTAL = re.compile(r"합계: ([\d,]+)원")


def mentions_amount(answer: str, n: int) -> bool:
    """답변에 금액 n이 있는가. 390,000원 / 390000원 / 39만원 / 5만8천원 모두 같은 금액으로 본다.
    다른 금액의 일부(390,000원 안의 90,000원, 10,000원 안의 0원)는 같은 금액이 아니다 (I-09)."""
    text = answer.replace(" ", "")
    forms = {f"{n:,}원", f"{n}원"}
    man, rest = divmod(n, 10_000)
    if man:
        forms.add(f"{man:,}만원" if not rest else f"{man:,}만{rest:,}원")
        if rest and rest % 1000 == 0:
            forms.add(f"{man:,}만{rest // 1000}천원")
    if n == 0 and "지급되지않" in text:
        return True
    return any(re.search(r"(?<![\d,])" + re.escape(f), text) for f in forms)


def last_total(messages: list[dict]) -> str | None:
    """이번 질문 이후 계산기가 돌려준 마지막 합계."""
    for m in reversed(messages):
        if m["role"] == "user":
            return None
        if m["role"] == "tool" and (hit := TOTAL.search(m["content"])):
            return hit.group(1)
    return None


def rewrite_request(messages: list[dict], fixes: int) -> dict | None:
    """최종 답에 계산기 합계가 없으면 다시 쓰라는 메시지를 돌려준다. 통과하거나 횟수를 다 쓰면 None."""
    total = last_total(messages)
    answer = messages[-1].get("content", "")
    if total and not mentions_amount(answer, int(total.replace(",", ""))) and fixes < MAX_FIX:
        return {
            "role": "user",
            "content": f"[검사] 계산기 합계는 {total}원인데 답변에 이 금액이 없습니다. 계산기 결과대로 답변을 다시 쓰세요.",
        }
    return None
