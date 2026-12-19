"""UC-08 모델 학습 파이프라인 — features/model_pipeline.feature 를 그대로 실행한다.

Kaggle·Ollama·평가·HF는 가짜 어댑터로 바꿔 끼운다 (ADR-017). 실행 기록 저장은 실제 FileRunStore(임시 폴더)를 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from regulation_agent.lab.pipeline.adapter.run_store import FileRunStore
from regulation_agent.lab.pipeline.application.publish import publish
from regulation_agent.lab.pipeline.application.run_pipeline import Deps, PipelineStopped, run_pipeline
from regulation_agent.lab.pipeline.domain.metrics import EvalMetrics
from regulation_agent.lab.pipeline.domain.run import Fingerprint, RunId, Stage, Status, TrainingRun

scenarios("model_pipeline.feature")

KAGGLE_TOKEN, HF_TOKEN = "KGAT_fake_kaggle_token_123456789", "hf_fake_hf_token_abcdefghijklmn"
RUN_ID = RunId("ko-toolcall-4b-v2")
SHAS = {"train.jsonl": "a" * 64, "val.jsonl": "b" * 64}
ITEMS = [{"id": f"V{i:02d}", "type": t, "tool": True, "arg": True if t == "calc" else None, "ans": True}
         for i, t in enumerate(["calc"] * 8 + ["search"] * 8 + ["refuse"] * 4, 1)]   # 20문항 가짜 평가셋


def metrics(overrides: dict[str, bool] | None = None) -> EvalMetrics:
    items = [dict(it, ans=(overrides or {}).get(it["id"], it["ans"])) for it in ITEMS]
    return EvalMetrics.from_items(items)


class FakeData:
    def __init__(self):
        self.errors: list[str] = []

    def problems(self):
        return self.errors

    def files(self):
        return {n: Path(n) for n in SHAS}

    def file_shas(self):
        return dict(SHAS)


class FakePlatform:
    def __init__(self):
        self.calls: list[str] = []
        self.remaining = 24.8
        self.remote_fp: str | None = None
        self.status = "complete"
        self.log = ""
        self.outputs = {"train": {"gguf", "adapter"}, "merge": {"gguf"}}

    def _c(self, name):
        self.calls.append(name)

    def quota(self):
        self._c("quota"); return self.remaining, "2026-12-26T00:00:00+00:00"

    def dataset_fingerprint(self):
        self._c("dataset_fingerprint"); return self.remote_fp

    def upload_dataset(self, files, fingerprint):
        self._c("upload_dataset"); return f"업로드 완료 (토큰 {KAGGLE_TOKEN})"   # CLI 출력에 비밀값이 섞인 경우

    def push_kernel(self, run, kind):
        self._c(f"push_{kind}"); return f"smjeong88/{run.run_id}-{kind}"

    def kernel_status(self, ref):
        self._c("status"); return self.status

    def kernel_log(self, ref):
        self._c("log"); return self.log

    def download_output(self, ref, dest):
        self._c("download")
        kind = ref.rsplit("-", 1)[1]
        dest.mkdir(parents=True, exist_ok=True)
        out = {}
        for k in self.outputs[kind]:
            p = dest / (f"{kind}.gguf" if k == "gguf" else "lora-adapter")
            p.write_text("x") if k == "gguf" else p.mkdir(exist_ok=True)
            out[k] = p
        return out


class FakeRuntime:
    def __init__(self):
        self.source = "gguf"
        self.registered: list[str] = []

    def register(self, gguf, name):
        self.registered.append(name)

    def template_source(self, name):
        return self.source


class FakeEvaluator:
    def __init__(self):
        self.result = metrics()
        self.calls = 0

    def evaluate(self, model):
        self.calls += 1
        return self.result, "bench/results/fake.json"


class FakeRegistry:
    def __init__(self):
        self.calls = 0

    def upload(self, run, public):
        self.calls += 1
        return "https://huggingface.co/smjeong88/ko-toolcall-4b"


class NoWait:
    def wait(self, seconds):
        pass


class Ctx:
    def __init__(self, root: Path):
        self.root = root
        self.store = FileRunStore(root)
        self.data, self.platform, self.runtime = FakeData(), FakePlatform(), FakeRuntime()
        self.evaluator, self.registry = FakeEvaluator(), FakeRegistry()
        self.said: list[str] = []
        self.error: str = ""
        self.run: TrainingRun | None = None
        self.report = ""

    def deps(self) -> Deps:
        return Deps(self.data, self.platform, self.runtime, self.evaluator, self.store, NoWait(),
                    self.said.append, [KAGGLE_TOKEN, HF_TOKEN], estimate_hours=5.5, poll_seconds=600)


def items_for(overrides: dict[str, bool]) -> list[dict]:
    return [dict(it, ans=overrides.get(it["id"], it["ans"])) for it in ITEMS]


@pytest.fixture
def ctx(tmp_path) -> Ctx:
    return Ctx(tmp_path)


def start(ctx: Ctx) -> None:
    try:
        ctx.run = run_pipeline(RUN_ID, ctx.deps())
    except PipelineStopped as e:
        ctx.error = str(e)
    ctx.run = ctx.store.load(str(RUN_ID))


def write_baseline(ctx: Ctx, items: list[dict]) -> None:
    (ctx.root / "bench/results").mkdir(parents=True, exist_ok=True)
    (ctx.root / "bench/results/base.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    hf = ctx.root / "hf/ko-toolcall-4b"
    hf.mkdir(parents=True, exist_ok=True)
    (hf / "release.json").write_text(json.dumps({"version": "v1", "eval": "bench/results/base.json"}), encoding="utf-8")


def finished_run(ctx: Ctx, upto: Stage) -> TrainingRun:
    run = TrainingRun(RUN_ID, Fingerprint.combine(SHAS), dict(SHAS))
    run.kernels["train"] = "smjeong88/ko-toolcall-4b-v2-train"
    run.artifacts["gguf"] = str(ctx.root / "x.gguf")
    for s in Stage:
        run.start(s); run.complete(s, "앞선 실행")
        if s == upto:
            break
    return run


# ---------------- 조건 ----------------
@given("학습 데이터에 인용 오류가 있는 줄이 1개 있다")
def _(ctx):
    ctx.data.errors = ["train.jsonl:7 검색 결과 밖 인용 ['여비규정:제99조']"]


@given("Kaggle 데이터셋 최신 버전의 지문이 지금 학습 데이터 지문과 같다")
def _(ctx):
    ctx.platform.remote_fp = str(Fingerprint.combine(SHAS))


@given(parsers.parse("이번 주 Kaggle GPU 남은 시간이 {h:d}시간이다"))
def _(ctx, h):
    ctx.platform.remaining = float(h)


@given(parsers.parse("예상 학습 시간이 {h:d}시간이다"))
def _(ctx, h):
    ctx.estimate = float(h)


@given(parsers.parse('Kaggle 노트북이 "{msg}" 로그를 남기고 실패했다'))
def _(ctx, msg):
    ctx.platform.status, ctx.platform.log = "error", f"Traceback ...\ntorch.OutOfMemoryError: {msg}. Tried to allocate 2.3 GiB"


@given("Kaggle 결과에 어댑터는 있고 GGUF는 없다")
def _(ctx):
    ctx.platform.outputs["train"] = {"adapter"}


@given(parsers.parse('실행 기록에 "{stage}"까지 끝났다고 적혀 있다'))
def _(ctx, stage):
    ctx.store.save(finished_run(ctx, Stage(stage)))


@given("Ollama에 등록한 모델의 템플릿이 Go 템플릿이다")
def _(ctx):
    ctx.runtime.source = "go"


@given(parsers.parse("이전 공개 모델의 답 정확도가 {pct:d}%이다"))
def _(ctx, pct):
    assert pct == 80
    write_baseline(ctx, items_for({"V01": False, "V02": False, "V03": False, "V09": False}))   # 20문항 중 16개 = 80%


@given(parsers.parse("새 모델의 답 정확도가 {pct:d}%이고 V09 문항이 실패에서 성공으로 바뀌었다"))
def _(ctx, pct):
    assert pct == 85
    ctx.evaluator.result = metrics({"V01": False, "V02": False, "V03": False})              # 17개 = 85%, V09 개선


@given(parsers.parse("이전 공개 모델의 범위 밖 거절이 {pct:d}%이다"))
def _(ctx, pct):
    write_baseline(ctx, items_for({}))


@given(parsers.parse("새 모델의 범위 밖 거절이 {pct:d}%이다"))
def _(ctx, pct):
    assert pct == 80
    ctx.evaluator.result = metrics({"V20": False})   # 거절 4문항 중 3개 = 75% (100% 미만이면 실패)


@given("환경 변수에 Kaggle 토큰과 HF 토큰이 있다")
def _(ctx):
    pass   # Deps.secrets 로 넘긴다


# ---------------- 행동 ----------------
@when("파이프라인을 시작하면")
@when("파이프라인이 상태를 확인하면")
@when("파이프라인이 결과를 확인하면")
@when("같은 실행 ID로 파이프라인을 다시 시작하면")
@when("파이프라인이 등록 결과를 확인하면")
@when("파이프라인이 한 번 끝까지 실행되면")
def _(ctx):
    if hasattr(ctx, "estimate"):
        d = ctx.deps(); d.estimate_hours = ctx.estimate
        try:
            run_pipeline(RUN_ID, d)
        except PipelineStopped as e:
            ctx.error = str(e)
        ctx.run = ctx.store.load(str(RUN_ID))
        return
    start(ctx)


@when("비교 리포트를 만들면")
def _(ctx):
    start(ctx)
    ctx.report = (ctx.root / ctx.run.artifacts["report"]).read_text(encoding="utf-8")


@when("공개 명령을 실행하면")
def _(ctx):
    start(ctx)
    try:
        publish(str(RUN_ID), ctx.store, ctx.registry, secrets=[KAGGLE_TOKEN, HF_TOKEN])
    except PipelineStopped as e:
        ctx.error = str(e)


# ---------------- 결과 ----------------
@then(parsers.re(r'"(?P<msg>[^"]+)"(?:으)?로 멈춘다'))
def _(ctx, msg):
    assert msg in ctx.error, ctx.error
    assert ctx.run.failed_stage is not None


@then("Kaggle 호출은 0번이다")
def _(ctx):
    assert ctx.platform.calls == []


@then("데이터셋 업로드는 건너뛴다")
def _(ctx):
    assert "upload_dataset" not in ctx.platform.calls
    assert ctx.run.records[Stage.DATASET].status == Status.SKIPPED


@then("학습 노트북에는 지금 데이터 지문이 들어 있다")
def _(ctx):
    from regulation_agent.lab.pipeline.adapter.notebook import build_kernel_notebook
    src = "".join(c["source"] for c in build_kernel_notebook(ctx.run, "train")["cells"])
    assert f'TRAIN_SHA = "{SHAS["train.jsonl"]}"' in src and f'VAL_SHA = "{SHAS["val.jsonl"]}"' in src
    assert "push_train" in ctx.platform.calls


@then("노트북은 실행되지 않는다")
def _(ctx):
    assert not any(c.startswith("push_") for c in ctx.platform.calls)


@then(parsers.parse('"{cause}"이 원인으로 표시된다'))
def _(ctx, cause):
    assert cause in ctx.error and cause in ctx.run.records[Stage.WAIT].note


@then("내려받기 단계로 넘어가지 않는다")
def _(ctx):
    assert "download" not in ctx.platform.calls
    assert ctx.run.records[Stage.DOWNLOAD].status == Status.PENDING


@then("합치기 전용 노트북을 실행한다")
def _(ctx):
    assert "push_merge" in ctx.platform.calls and "gguf" in ctx.run.artifacts


@then("학습 노트북은 다시 실행하지 않는다")
def _(ctx):
    assert ctx.platform.calls.count("push_train") == 1


@then(parsers.parse('"{stage}" 단계부터 진행한다'))
def _(ctx, stage):
    assert ctx.runtime.registered == ["ko-toolcall-4b:v2"]
    assert ctx.run.records[Stage(stage)].note != "앞선 실행"
    assert ctx.run.records[Stage.DOWNLOAD].note == "앞선 실행"


@then("평가는 실행되지 않는다")
def _(ctx):
    assert ctx.evaluator.calls == 0


@then(parsers.parse('리포트에 "{text}"가 있다'))
def _(ctx, text):
    assert f"답 정확도 (전체) {text}" in ctx.report


@then(parsers.parse('좋아진 문항 목록에 "{qid}"가 있다'))
def _(ctx, qid):
    assert f"좋아진 문항: {qid}" in ctx.report


@then(parsers.parse('"{msg}"로 거부된다'))
def _(ctx, msg):
    assert msg in ctx.error.replace("회귀 검문 실패로 공개 거부", "회귀 검문 실패"), ctx.error


@then("Hugging Face 호출은 0번이다")
def _(ctx):
    assert ctx.registry.calls == 0


@then("실행 기록·로그·리포트 어디에도 토큰 값이 없다")
def _(ctx):
    assert ctx.run.next_stage() is None, ctx.error
    texts = [p.read_text(encoding="utf-8") for p in ctx.root.rglob("*") if p.is_file() and p.suffix in (".json", ".md", ".log")]
    texts.append("\n".join(ctx.said))
    assert "업로드 완료 (토큰 ***)" in ctx.run.records[Stage.DATASET].note
    for t in texts:
        assert KAGGLE_TOKEN not in t and HF_TOKEN not in t
