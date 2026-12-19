"""Kaggle 실패 원인 진단, GPU 시간 정책, 비밀값 가리기."""
from __future__ import annotations

import re
from dataclasses import dataclass

# (로그 패턴, 원인과 조치) — 4주차에 실제로 겪은 실패부터
KNOWN_FAILURES: tuple[tuple[str, str], ...] = (
    (r"CUDA out of memory|OutOfMemoryError", "메모리 부족 — MAX_LEN이나 배치를 줄이거나 loss 계산 범위를 확인"),
    (r"torchao", "torchao 버전 충돌 — 첫 셀의 pip uninstall torchao 확인"),
    (r"지문이 맞는 파일|sha256", "데이터 지문 불일치 — 데이터셋 버전과 노트북 지문 확인"),
    (r"No space left on device", "디스크 부족 — 중간 파일 삭제"),
    (r"exceeded the maximum|timed? ?out", "실행 시간 초과 — Kaggle 1회 실행 한도(12시간)"),
    (r"ModuleNotFoundError|ImportError", "라이브러리 설치·버전 문제 — 첫 셀의 pip 설치 확인"),
)


def diagnose(log: str) -> str:
    for pattern, cause in KNOWN_FAILURES:
        if re.search(pattern, log, re.I):
            return cause
    tail = [ln for ln in log.strip().splitlines() if ln.strip()][-1:] or ["(로그 없음)"]
    return f"알 수 없는 원인 — 로그 마지막 줄: {tail[0][:200]}"


@dataclass(frozen=True)
class QuotaPolicy:
    margin: float = 1.2   # 예상 시간의 20% 여유

    def allows(self, remaining_hours: float, estimate_hours: float) -> bool:
        return remaining_hours >= estimate_hours * self.margin


def redact(text: str, secrets: list[str] | tuple[str, ...]) -> str:
    for s in secrets:
        if s and len(s) >= 8:
            text = text.replace(s, "***")
    return text
