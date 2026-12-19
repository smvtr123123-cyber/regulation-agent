"""평가 지표, 회귀 검문, 전후 비교 (UC-08 9~10단계, ADR-020)."""
from __future__ import annotations

from dataclasses import dataclass, field

# 키 → (이름, 대상 문항 유형, 채점 항목). bench/agent_eval.py 요약표와 같은 정의
METRICS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "tool": ("도구 선택", ("calc", "search", "refuse"), "tool"),
    "arg": ("계산 인자 정확도", ("calc",), "arg"),
    "amount": ("계산 답 금액 정확도", ("calc",), "ans"),
    "regulation": ("규정 답 조항 포함", ("search",), "ans"),
    "refusal": ("범위 밖 거절", ("refuse",), "ans"),
    "overall": ("답 정확도 (전체)", ("calc", "search", "refuse"), "ans"),
}


@dataclass(frozen=True)
class EvalMetrics:
    rates: dict[str, float]                    # 키 → 0~100
    items: dict[str, bool] = field(default_factory=dict)   # 문항 ID → 답 정답 여부

    @classmethod
    def from_items(cls, items: list[dict]) -> "EvalMetrics":
        rates = {}
        for key, (_, types, field_) in METRICS.items():
            xs = [bool(it[field_]) for it in items if it.get("type") in types and it.get(field_) is not None]
            if xs:
                rates[key] = round(100 * sum(xs) / len(xs), 1)
        return cls(rates, {it["id"]: bool(it.get("ans")) for it in items if it.get("ans") is not None})

    def to_dict(self) -> dict:
        return {"rates": self.rates, "items": self.items}

    @classmethod
    def from_dict(cls, d: dict) -> "EvalMetrics":
        return cls(dict(d["rates"]), dict(d.get("items") or {}))


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"passed": self.passed, "reasons": list(self.reasons)}


@dataclass(frozen=True)
class RegressionGate:
    """지표별 max_drop(%p) 넘게 떨어지면 실패. must_keep 지표는 그 값 미만이면 실패 (기준 모델이 없어도 적용)."""
    max_drop: float = 5.0
    must_keep: tuple[tuple[str, float], ...] = (("refusal", 100.0),)

    def check(self, baseline: EvalMetrics | None, new: EvalMetrics) -> GateResult:
        reasons = []
        for key, floor in self.must_keep:
            if key in new.rates and new.rates[key] < floor:
                reasons.append(f"{METRICS[key][0]} {new.rates[key]:g}% < 필수 {floor:g}%")
        if baseline:
            for key, before in baseline.rates.items():
                after = new.rates.get(key)
                if after is not None and before - after > self.max_drop:
                    reasons.append(f"{METRICS[key][0]} {before:g}% → {after:g}% ({after - before:+.1f}%p, 허용 -{self.max_drop:g}%p)")
        return GateResult(not reasons, tuple(reasons))


@dataclass(frozen=True)
class Comparison:
    rows: tuple[tuple[str, float | None, float | None], ...]   # (지표 이름, 전, 후)
    improved: tuple[str, ...]
    regressed: tuple[str, ...]


def compare(baseline: EvalMetrics | None, new: EvalMetrics) -> Comparison:
    base = baseline or EvalMetrics({})
    rows = tuple((name, base.rates.get(k), new.rates.get(k)) for k, (name, _, _) in METRICS.items())
    common = sorted(set(base.items) & set(new.items))
    return Comparison(rows,
                      tuple(i for i in common if new.items[i] and not base.items[i]),
                      tuple(i for i in common if base.items[i] and not new.items[i]))


def render_report(run_id: str, baseline_name: str, cmp: Comparison, gate: GateResult) -> str:
    pct = lambda v: "-" if v is None else f"{v:g}%"  # noqa: E731
    lines = [f"# 학습 파이프라인 리포트 — {run_id}", "",
             f"비교 기준: {baseline_name or '없음 (첫 공개)'}", "",
             "| 지표 | 이전 | 이번 |", "|---|---|---|",
             *[f"| {n} | {pct(b)} | {pct(a)} |" for n, b, a in cmp.rows], "",
             "변화: " + ", ".join(f"{n} {pct(b)} → {pct(a)}" for n, b, a in cmp.rows if a is not None), "",
             f"- 좋아진 문항: {', '.join(cmp.improved) or '없음'}",
             f"- 나빠진 문항: {', '.join(cmp.regressed) or '없음'}", "",
             f"## 회귀 검문: {'통과' if gate.passed else '실패 — 공개 불가'}"]
    lines += [f"- {r}" for r in gate.reasons]
    return "\n".join(lines) + "\n"
