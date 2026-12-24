---
license: apache-2.0
language:
- ko
base_model: Qwen/Qwen3-4B-Instruct-2507
pipeline_tag: text-generation
tags:
- gguf
- qlora
- lora
- tool-calling
- function-calling
- agent
- korean
- ollama
---

# ko-toolcall-4b

> **개인 학습 프로젝트입니다.** 한국산업단지공단과 무관하며, 공단이 공개한 규정 문서만 사용했습니다.
> *Personal learning project. Not affiliated with or endorsed by Korea Industrial Complex Corporation; built only from its publicly released regulations.*

한국어 **사내 규정 도우미 에이전트**용 도구 호출(tool calling) 모델입니다.
[Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)을 QLoRA로 파인튜닝해,
질문을 보고 **어떤 도구를, 어떤 인자로 부를지** 정하고, 도구 결과를 근거 조항과 함께 짧게 답하도록 학습했습니다.

A Korean tool-calling model fine-tuned (QLoRA) from Qwen3-4B-Instruct-2507 for an internal-regulation assistant agent
(travel expense calculator + regulation search). Knowledge stays in the tools; the model learns *behavior*.

- 학습·평가 코드: https://github.com/smvtr123123-cyber/regulation-agent
- 학습 리포트: [docs/week4-training.md](https://github.com/smvtr123123-cyber/regulation-agent/blob/main/docs/week4-training.md)

## 무엇을 배웠나 — 지식이 아니라 행동
| 가르친 행동 | 예 |
|---|---|
| 도구 선택 | 금액 질문 → `calculate_travel_expense`, 규정 질문 → `search_regulation` |
| 인자 추출 | "3급, 광주 1박 2일, 숙소 7만원, 버스 왕복 5만 4천원" → `grade, area, same_day, days, nights, region, …` |
| 근거 인용 | 도구 결과의 조항만 근거로 마지막 줄에 인용 |
| 범위 밖 거절 | 규정과 무관한 질문은 정해진 문구로 거절 |
| 후속 질문 | "그럼 3박이면?" → 직전 인자를 유지하고 바뀐 값만 다시 계산 |

여비 금액표와 규정 조항은 **모델이 외우지 않습니다.** 금액은 계산기 코드가, 조항은 검색(RAG)이 제공합니다.
규정이 바뀌어도 재학습 없이 도구 쪽 데이터만 바꾸면 됩니다.

## 평가 (학습 데이터와 분리한 평가셋 40문항, 짧은 시스템 프롬프트, temperature 0)
| 지표 | Qwen3-4B-Instruct-2507 (Q4) | **ko-toolcall-4b (Q4_K_M)** |
|---|---|---|
| 도구 선택 | 88% | **95%** |
| 계산 인자 정확도 | 50% | **75%** |
| 계산 답 금액 | 75% | **83%** |
| 규정 답 (정답 조항 포함) | 60% | 60% |
| 범위 밖 거절 | 0% | **100%** |
| **전체 답 정확도** | 60% | **80%** |
| 평균 응답 (GTX 1070) | 8.5초 | **5.5초** |

평가 문항의 정답 조항은 학습 데이터에서 제외해, 처음 보는 조항에서도 "검색해서 근거를 들어 답하기"를 하는지 측정했습니다.

## 파일
| 파일 | 내용 |
|---|---|
| `ko-toolcall-4b-Q4_K_M.gguf` | 합친 모델, 4bit 양자화 (2.4GB) — Ollama·llama.cpp용 |
| `lora-adapter/` | LoRA 어댑터 (transformers + peft용, 베이스 모델에 얹어 사용) |
| `tools.json` | 학습에 쓴 **시스템 프롬프트와 도구 정의** — 같은 성능을 내려면 이대로 쓰세요 |
| `template` | Ollama용 대화 형식 — `ollama pull` 때 자동으로 적용됩니다 |
| `loss.png` | 학습·검증 손실 곡선 |

## 사용법
### Ollama
```bash
ollama pull hf.co/smjeong88/ko-toolcall-4b:Q4_K_M
```
저장소의 `template` 파일이 학습 때와 같은 대화 형식을 만들어 줍니다. **별도 TEMPLATE을 지정하지 마세요.**
두 도구의 설명은 학습 때 글 그대로 템플릿에 들어 있어, `tools.json`의 설명을 고쳐 넘겨도 반영되지 않습니다.

> **2026-12-24 이전에 받았다면 위 명령으로 다시 받아 주세요.** 그 전에는 `template` 파일이 없어 Ollama에서
> 다른 형식이 적용됐고, 도구 호출이 글로 나오거나 인자가 빠졌습니다. 모델 파일은 그대로라 금방 끝납니다.

이 템플릿으로 같은 40문항을 다시 재면 전체 답 정확도는 88%, 계산 인자 정확도는 96%입니다(위 표는 공개 당시 측정값).

`/api/chat`에 `tools.json`의 `system`을 시스템 메시지로, `tools`를 `tools`로 넘기고, `"think": false`, `temperature: 0`을 권장합니다.

### transformers + peft
```python
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel
base = AutoModelForCausalLM.from_pretrained("Qwen/Qwen3-4B-Instruct-2507", torch_dtype="auto", device_map="auto")
model = PeftModel.from_pretrained(base, "smjeong88/ko-toolcall-4b", subfolder="lora-adapter")
tok = AutoTokenizer.from_pretrained("smjeong88/ko-toolcall-4b", subfolder="lora-adapter")
```

## 학습
| 항목 | 값 |
|---|---|
| 방식 | QLoRA — 4bit nf4 베이스 고정, LoRA r=16, α=32, dropout 0.05, q/k/v/o/gate/up/down |
| 손실 | 어시스턴트 토큰 위치에서만 계산 (사용자 질문·도구 결과 제외) |
| 데이터 | 학습 1,101 / 검증 58 대화 (4,096토큰 초과 22건 제외) |
| 하이퍼파라미터 | 2 epoch, lr 2e-4, 유효 배치 16 (1 × 누적 16), fp16, gradient checkpointing |
| 환경 | Kaggle T4 16GB 1장, 284분 |
| 최종 손실 | 학습 0.0057, 검증 0.0115 (검증 손실 끝까지 하강) |

### 데이터
공개 데이터만 사용했습니다. 원문은 [ALIO 공공기관 경영정보 공개시스템](https://www.alio.go.kr)에 공개된
한국산업단지공단 규정(여비·복무·국외출장·유연근무·법인카드)입니다.
- 여비 계산·후속 질문·거절 대화 1,020건: 스크립트로 생성, 금액은 계산기 코드로 계산해 정답 보장
- 규정 검색 답변 163건: Qwen3-8B로 증류한 뒤, 인용 조항이 실제 검색 결과에 있는 것만 채택

학습 데이터와 규정 원문은 재배포하지 않습니다(생성 스크립트는 GitHub 저장소에 있습니다).

## 한계
- **특정 기관·특정 도구 전용**입니다. 위 두 도구와 시스템 프롬프트에 맞춰 학습했으므로 범용 도구 호출 모델이 아닙니다.
- 알려진 약점: 광역시가 아닌 대도시(창원·포항)를 광역시로 분류, 짧은 후속 질문("공용차면?")에서 직전 인자 유실,
  일부 복무 질문(병가·건강검진)을 범위 밖으로 과잉 거절.
- 4B 모델이므로 틀릴 수 있습니다. 실제 여비 정산·인사 판단에는 원문 규정과 담당 부서 확인이 필요합니다.

## 라이선스
베이스 모델(Qwen3-4B-Instruct-2507)과 같은 Apache 2.0.
