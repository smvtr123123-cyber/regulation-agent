"""Kaggle 학습 노트북(week4_qlora_kaggle.ipynb)을 만드는 스크립트.

노트북을 직접 고치지 말고 이 파일을 고친 뒤 다시 실행한다:
    uv run python notebooks/build_notebook.py
"""
import json
import pathlib

CELLS: list[tuple[str, str]] = []


def md(s: str) -> None:
    CELLS.append(("markdown", s.strip()))


def code(s: str) -> None:
    CELLS.append(("code", s.strip()))


md("""
# 4주차 · Ko-ToolCall-4B QLoRA 학습 (Kaggle T4)

`Qwen/Qwen3-4B-Instruct-2507`를 여비 계산·규정 검색 도구 호출 데이터(1,123건)로 QLoRA 학습하고,
Ollama에 넣을 수 있는 **GGUF(Q4_K_M)** 파일까지 만든다.

**실행 전 설정 (오른쪽 패널 Session options)**
1. Accelerator: **GPU T4 x2** (1장만 사용)
2. Internet: **On** (베이스 모델·llama.cpp 내려받기)
3. Input: 데이터셋 `regulation-agent-sft-v1` 추가 (`train.jsonl`, `val.jsonl`)

**실행 방법**: 오른쪽 위 **Save Version → Save & Run All (Commit)**. 브라우저를 닫아도 끝까지 돈다 (약 1.5~2.5시간).
끝나면 버전 페이지의 **Output** 탭에서 `ko-toolcall-4b-Q4_K_M.gguf`, `lora-adapter/`, `train_report.json`을 받는다.
""")

code("""
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "0"   # T4 2장 중 1장만: 4bit 모델은 여러 장 자동 분산(DataParallel)이 안 된다
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"   # 긴 대화에서 메모리 조각화로 OOM 나는 것을 줄인다
# Kaggle 기본 이미지의 torchao 0.10은 최신 peft가 거부한다 (V3가 학습 284분 뒤 합치기에서 ImportError). 우리는 안 쓰므로 지운다
!pip uninstall -y -q torchao
!pip install -q "transformers>=4.53,<5" "peft>=0.15,<1" "bitsandbytes>=0.45" "accelerate>=1.6"
""")

md("## 1. 설정과 데이터")

code("""
import glob, json, time, random
BASE = "Qwen/Qwen3-4B-Instruct-2507"
MAX_LEN = 4096            # 이보다 긴 대화는 학습에서 뺀다 (T4 메모리). 3072면 규정 검색 데이터 1/3이 빠진다
EPOCHS = 2
LR = 2e-4
OUT = "/kaggle/working"
ADAPTER = f"{OUT}/lora-adapter"
GGUF = f"{OUT}/ko-toolcall-4b-Q4_K_M.gguf"
random.seed(0)

import hashlib
# 내 PC의 수정본(2026-12-17, 학습 1,123건) 지문. 데이터셋 버전이 여러 개여도 이 파일로만 학습한다
TRAIN_SHA = "2574ddc3655420a3f75e4f6e4f9fd2ee0d0253e4125163fb0a83bdc8e3d48e97"
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
VAL_SHA = "6d62552ceffdafb93ff94891b5dca22c7ffef3ea004853d55d2a9c1a29f801dc"

def find(name, want):  # Input 전체에서 지문이 맞는 파일을 찾는다. train과 val이 서로 다른 데이터셋에 있어도 된다
    cands = glob.glob(f"/kaggle/input/**/{name}", recursive=True)
    assert cands, f"{name}이 없습니다. 오른쪽 Input에서 데이터셋을 추가하세요"
    for p in cands:
        print("발견:", p, "← 맞는 파일" if sha(p) == want else "(다른 버전)")
    ok = [p for p in cands if sha(p) == want]
    assert ok, f"수정본 {name}이 없습니다. 내 PC의 data/sft/{name}을 올렸는지 확인하세요"
    return ok[0]

load = lambda p: [json.loads(l) for l in open(p, encoding="utf-8")]
train_rows, val_rows = load(find("train.jsonl", TRAIN_SHA)), load(find("val.jsonl", VAL_SHA))
print(len(train_rows), len(val_rows))
""")

md("""
## 2. 토큰화 — 어시스턴트 답변에만 손실(loss)을 건다

대화 전체를 Qwen 채팅 형식으로 펼친 뒤, **어시스턴트가 말한 부분(도구 호출 JSON + 최종 답)**만 정답으로 학습한다.
시스템 프롬프트·질문·도구 결과는 입력으로만 쓰고 손실에서 뺀다 (`-100`).
""")

code("""
from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(BASE)

def render(msgs, tools, gen=False):
    return tok.apply_chat_template(msgs, tools=tools, tokenize=False, add_generation_prompt=gen)

def encode(row):
    msgs, tools = row["messages"], row.get("tools")
    full = render(msgs, tools)
    spans = []
    for i, m in enumerate(msgs):
        if m["role"] != "assistant":
            continue
        start = render(msgs[:i], tools, gen=True)   # ...<|im_start|>assistant\\n 까지
        end = render(msgs[:i + 1], tools)           # 이 답변의 <|im_end|>\\n 까지
        if not (full.startswith(start) and full.startswith(end)):
            return None                             # 템플릿이 앞부분을 바꾸는 경우 (없어야 정상)
        spans.append((len(start), len(end)))
    enc = tok(full, return_offsets_mapping=True, add_special_tokens=False)
    labels = [t if any(a <= s < b for a, b in spans) else -100
              for t, (s, _) in zip(enc["input_ids"], enc["offset_mapping"])]
    return {"input_ids": enc["input_ids"], "labels": labels}

def build(rows):
    out, bad, long = [], 0, 0
    for r in rows:
        e = encode(r)
        if e is None:
            bad += 1
        elif len(e["input_ids"]) > MAX_LEN:
            long += 1
        else:
            out.append(e)
    return out, bad, long

train_ds, bad, long = build(train_rows)
val_ds, vbad, vlong = build(val_rows)
lens = sorted(len(e["input_ids"]) for e in train_ds)
print(f"학습 {len(train_ds)}건 (템플릿 불일치 {bad}, 길이 초과 {long}) / 검증 {len(val_ds)}건")
print("토큰 길이 중앙값", lens[len(lens) // 2], "최대", lens[-1])

# 무엇을 학습하는지 눈으로 확인: 손실이 걸린 토큰만 이어 붙여 본다
ex = train_ds[0]
print("---- 학습 대상(정답) 부분 ----")
print(tok.decode([t for t, l in zip(ex["input_ids"], ex["labels"]) if l != -100]))
""")

md("## 3. 4bit 베이스 모델 + LoRA")

code("""
import torch
from transformers import AutoModelForCausalLM, BitsAndBytesConfig
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                         bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True)
model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=bnb, device_map={"": 0},
                                             torch_dtype=torch.float16, attn_implementation="sdpa")
model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
model = get_peft_model(model, LoraConfig(
    r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
model.print_trainable_parameters()
print(f"GPU 메모리 {torch.cuda.memory_allocated() / 2**30:.1f} GB")
""")

md("## 4. 학습")

code("""
import torch.nn.functional as F
from transformers import Trainer, TrainingArguments


# 손실을 정답(어시스턴트) 토큰 위치에서만 계산한다.
# 기본 방식은 (대화 길이 x 어휘 15만 개) 점수표를 만들어 4천 토큰 대화에서 2GB 넘게 더 쓴다 (Version 2 OOM).
# 정답 토큰은 전체의 약 18%라 그 위치만 계산하면 같은 손실을 훨씬 적은 메모리로 얻는다.
class SpanLossTrainer(Trainer):

    def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
        base = model.get_base_model()                      # LoRA가 끼워진 Qwen3ForCausalLM
        hidden = base.model(input_ids=inputs["input_ids"], attention_mask=inputs["attention_mask"]).last_hidden_state
        y = inputs["labels"][:, 1:]                        # i번째 위치가 i+1번째 토큰을 맞힌다
        keep = y != -100
        logits = base.lm_head(hidden[:, :-1][keep]).float()
        loss = F.cross_entropy(logits, y[keep], reduction="sum")
        loss = loss / (num_items_in_batch if num_items_in_batch is not None else keep.sum().clamp(min=1))
        return (loss, {"loss": loss}) if return_outputs else loss


def collate(batch):
    n = max(len(b["input_ids"]) for b in batch)
    pad = tok.pad_token_id
    return {
        "input_ids": torch.tensor([b["input_ids"] + [pad] * (n - len(b["input_ids"])) for b in batch]),
        "labels": torch.tensor([b["labels"] + [-100] * (n - len(b["labels"])) for b in batch]),
        "attention_mask": torch.tensor([[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"])) for b in batch]),
    }

args = TrainingArguments(
    output_dir=f"/tmp/ckpt", num_train_epochs=EPOCHS, learning_rate=LR,
    per_device_train_batch_size=1, per_device_eval_batch_size=1, gradient_accumulation_steps=16,  # 실효 배치 16
    lr_scheduler_type="cosine", warmup_ratio=0.05, weight_decay=0.0,
    fp16=True,                      # T4는 bf16 미지원
    gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
    optim="paged_adamw_8bit",
    logging_steps=5, eval_strategy="steps", eval_steps=20, save_strategy="no",
    report_to="none", remove_unused_columns=False, prediction_loss_only=True,
)
trainer = SpanLossTrainer(model=model, args=args, train_dataset=train_ds, eval_dataset=val_ds, data_collator=collate)
t0 = time.time()
trainer.train()
train_min = (time.time() - t0) / 60
model.save_pretrained(ADAPTER)
tok.save_pretrained(ADAPTER)
print(f"학습 {train_min:.0f}분, 어댑터 저장: {ADAPTER}")
""")

code("""
import matplotlib.pyplot as plt
hist = trainer.state.log_history
tr = [(h["step"], h["loss"]) for h in hist if "loss" in h]
ev = [(h["step"], h["eval_loss"]) for h in hist if "eval_loss" in h]
plt.figure(figsize=(7, 3.5))
plt.plot(*zip(*tr), label="train"); plt.plot(*zip(*ev), "o-", label="val")
plt.xlabel("step"); plt.ylabel("loss"); plt.legend(); plt.grid(alpha=.3); plt.tight_layout()
plt.savefig(f"{OUT}/loss.png", dpi=120); plt.show()
""")

md("""
## 5. 빠른 점검 — 검증셋 첫 응답의 도구 호출

검증 대화마다 **첫 번째 어시스턴트 차례**를 생성해서 정답과 비교한다.
(도구를 불러야 하는가, 어떤 도구인가, 인자가 정확히 같은가.) 최종 평가는 PC의 Ollama에서 `bench/agent_eval.py`로 한다.
""")

code("""
import re
model.eval()
model.config.use_cache = True

def first_call(text):
    m = re.search(r"<tool_call>\\s*(\\{.*?\\})\\s*</tool_call>", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(1))
        return d.get("name"), d.get("arguments")
    except json.JSONDecodeError:
        return ("<JSON 오류>", None)

def gold_call(msg):
    tc = msg.get("tool_calls")
    if not tc:
        return None
    f = tc[0]["function"]
    return f["name"], f["arguments"]

ok_tool = ok_args = 0
samples = []
for r in val_rows:
    i = next(k for k, m in enumerate(r["messages"]) if m["role"] == "assistant")
    prompt = render(r["messages"][:i], r.get("tools"), gen=True)
    ids = tok(prompt, return_tensors="pt", add_special_tokens=False).to(0)
    with torch.no_grad():
        out = model.generate(**ids, max_new_tokens=256, do_sample=False)
    text = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=False)
    pred, gold = first_call(text), gold_call(r["messages"][i])
    same_tool = (pred is None) == (gold is None) and (pred is None or pred[0] == gold[0])
    ok_tool += same_tool
    ok_args += same_tool and (pred is None or pred[1] == gold[1])
    if len(samples) < 4:
        samples.append((r["messages"][i - 1]["content"], text.replace("<|im_end|>", "").strip()[:400]))

n = len(val_rows)
print(f"도구 판단 일치 {ok_tool}/{n} = {ok_tool / n:.0%}, 인자까지 일치 {ok_args}/{n} = {ok_args / n:.0%}")
for q, a in samples:
    print("\\nQ:", q, "\\nA:", a)
""")

code("""
report = {
    "base_model": BASE, "train_rows": len(train_ds), "val_rows": len(val_ds),
    "dropped": {"template": bad, "too_long": long}, "max_len": MAX_LEN,
    "epochs": EPOCHS, "lr": LR, "lora": {"r": 16, "alpha": 32}, "effective_batch": 16,
    "train_minutes": round(train_min, 1),
    "final_train_loss": tr[-1][1], "eval_loss": [e[1] for e in ev],
    "val_first_turn": {"tool_ok": ok_tool / n, "args_ok": ok_args / n},
}
json.dump(report, open(f"{OUT}/train_report.json", "w"), ensure_ascii=False, indent=2)
report
""")

md("""
## 6. 합치기(merge) → GGUF → Q4_K_M 양자화

LoRA를 16bit 베이스에 합친 뒤 llama.cpp로 GGUF 변환·양자화한다.
중간 파일(16bit 모델 8GB, f16 GGUF 8GB)은 `/tmp`에 두고 Output(20GB 한도)에는 최종 파일만 남긴다.
""")

code("""
import gc
del trainer, model
gc.collect(); torch.cuda.empty_cache()

from peft import PeftModel
base = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float16, device_map={"": "cpu"}, low_cpu_mem_usage=True)
merged = PeftModel.from_pretrained(base, ADAPTER).merge_and_unload()
merged.save_pretrained("/tmp/merged", safe_serialization=True)
tok.save_pretrained("/tmp/merged")
del base, merged; gc.collect()
!ls -lh /tmp/merged
""")

code("""
!git clone -q --depth 1 https://github.com/ggml-org/llama.cpp /tmp/llama.cpp
!pip install -q /tmp/llama.cpp/gguf-py sentencepiece protobuf
!python /tmp/llama.cpp/convert_hf_to_gguf.py /tmp/merged --outtype f16 --outfile /tmp/model-f16.gguf
!cmake -S /tmp/llama.cpp -B /tmp/llama.cpp/build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF > /tmp/cmake.log
!cmake --build /tmp/llama.cpp/build --target llama-quantize -j 4 > /tmp/build.log
!/tmp/llama.cpp/build/bin/llama-quantize /tmp/model-f16.gguf {GGUF} Q4_K_M | tail -3
!ls -lh {OUT}
""")

md("""
## 다음 단계 (내 PC)

1. Output 탭에서 `ko-toolcall-4b-Q4_K_M.gguf`와 `train_report.json`을 `regulation-agent/models/` 폴더에 받는다.
2. Ollama에 등록: `uv run python scripts/import_gguf.py models/ko-toolcall-4b-Q4_K_M.gguf ko-toolcall-4b`
3. 평가: `uv run python bench/agent_eval.py --model ko-toolcall-4b --prompt short`
""")


def save(name: str, cells: list[tuple[str, str]], gpu: bool) -> None:
    nb = {
        "cells": [
            {"cell_type": t, "metadata": {}, "source": s.splitlines(keepends=True),
             **({"outputs": [], "execution_count": None} if t == "code" else {})}
            for t, s in cells
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "kaggle": {"accelerator": "nvidiaTeslaT4" if gpu else "none", "isInternetEnabled": True, "isGpuEnabled": gpu},
        },
        "nbformat": 4, "nbformat_minor": 5,
    }
    out = pathlib.Path(__file__).with_name(name)
    out.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out, len(cells), "cells")


save("week4_qlora_kaggle.ipynb", CELLS, gpu=True)


# ---- 합치기·변환 전용 노트북: 이미 학습한 어댑터(학습 노트북 Output)로 GGUF만 만든다 ----
MERGE_START = len(CELLS)
md("""
# 4주차 · 학습된 LoRA 어댑터 → GGUF (재학습 없이)

학습 노트북(`week4_qlora_kaggle`)의 출력에 있는 `lora-adapter/`를 베이스 모델에 합치고 GGUF(Q4_K_M)로 만든다.
학습 노트북이 합치기 단계에서 멈췄을 때 284분 학습을 다시 하지 않으려고 만든 노트북이다. GPU는 필요 없다(CPU 약 20~40분).

**실행 전 설정 (오른쪽 패널)**
1. Accelerator: **None** (CPU)
2. Internet: **On**
3. Input: **Add Input → Your Work → Notebooks → `week4_qlora_kaggle`** (학습 노트북의 출력)
""")

code("""
!pip uninstall -y -q torchao
!pip install -q "transformers>=4.53,<5" "peft>=0.15,<1" "accelerate>=1.6"
""")

code("""
import glob, os, shutil, json
BASE = "Qwen/Qwen3-4B-Instruct-2507"
OUT = "/kaggle/working"
GGUF = f"{OUT}/ko-toolcall-4b-Q4_K_M.gguf"
found = glob.glob("/kaggle/input/**/lora-adapter/adapter_config.json", recursive=True)
assert found, "Input에 학습 노트북(week4_qlora_kaggle)의 출력을 추가하세요"
ADAPTER = os.path.dirname(found[0])
print("어댑터:", ADAPTER, os.listdir(ADAPTER))
for name in ("train_report.json", "loss.png"):   # 학습 기록도 같은 Output에 모아 둔다
    src = os.path.join(os.path.dirname(ADAPTER), name)
    if os.path.exists(src):
        shutil.copy(src, OUT)
if os.path.exists(f"{OUT}/train_report.json"):
    print(json.dumps(json.load(open(f"{OUT}/train_report.json")), ensure_ascii=False, indent=1))
""")

# 학습 노트북의 6절(합치기, GGUF) 셀을 그대로 다시 쓰되, 학습 변수 정리 줄은 뺀다
merge_cell = next(c for c in CELLS if "merge_and_unload" in c[1])
gguf_cell = next(c for c in CELLS if "llama-quantize" in c[1])
CELLS.append(("code", merge_cell[1].replace("del trainer, model\ngc.collect(); torch.cuda.empty_cache()\n", "import torch\nfrom transformers import AutoModelForCausalLM, AutoTokenizer\ntok = AutoTokenizer.from_pretrained(ADAPTER)\n")))
assert "AutoTokenizer" in CELLS[-1][1] and "del trainer" not in CELLS[-1][1]
CELLS.append(gguf_cell)
CELLS.append(("markdown", "끝나면 Output 탭에서 `ko-toolcall-4b-Q4_K_M.gguf`(약 2.5GB)와 `train_report.json`을 받아 `regulation-agent/models/`에 둔다."))
save("week4_merge_gguf.ipynb", CELLS[MERGE_START:], gpu=False)
