# regulation-agent

공공기관 내부규정(ALIO)과 법령 API로 만든 **가상 회사의 업무지원 에이전트**.
혼자서 ML 엔지니어 · AI 엔지니어 · AI 에이전트 엔지니어 역할을 차례로 경험하기 위한 학습용 토이 프로젝트입니다.

## 환경
- GPU: GTX 1070 8GB (로컬 추론은 Ollama), 파인튜닝은 Kaggle, vLLM 실습은 Modal
- Python 3.12 (uv로 관리)
- 모델: `qwen3:4b-instruct` (메인 LLM), `bge-m3` (임베딩), 비교용 `qwen3:4b`(Thinking-2507), `gemma4:e2b`
  - 주의: Ollama의 `qwen3:4b` 태그는 항상 생각하는 Thinking-2507 버전이라 `think=false`가 듣지 않음

## Day 1 측정 결과 (GTX 1070, Q4_K_M, num_ctx 4096)
| 모델 | tok/s | warm TTFT | 5문장 답변 토큰 수 |
|---|---|---|---|
| qwen3:4b-instruct | 44.1 | 0.03s | 약 200 |
| qwen3:4b (Thinking) | 42.5 | 0.03s | 1,600~2,400 (생각 과정 포함) |
| gemma4:e2b | 59.8 | 0.04s | 약 170 |

- 다른 모델이 GPU에 남아 있으면 속도가 44 → 25 tok/s로 떨어짐 → 벤치마크 전에 모든 모델을 내리도록 수정

## 폴더 구조
| 폴더 | 내용 | 주차 |
|---|---|---|
| `bench/` | 모델 크기·양자화별 속도·메모리·품질 벤치마크 | 1주차 · ML |
| `data/` | 규정 원문(`raw/`, git 제외), 골든셋 | 2주차 |
| `rag/` | 파싱, 조항 단위 청킹, 임베딩, 검색 | 2주차 · AI |
| `agent/` | 도구, LangGraph 에이전트, MCP 서버 | 3주차 · Agent |
| `finetune/` | Kaggle QLoRA 노트북, 학습 데이터 | 4주차 · ML |

## 실행
```powershell
uv sync
uv run bench/hello_bench.py
```

## 진행 기록
- [x] Day 1: 환경 준비 (uv, Python 3.12, Ollama 모델), 첫 tok/s 측정
- [ ] 1주차: 모델 벤치마크
- [ ] 2주차: 규정 RAG
- [ ] 3주차: 에이전트 + MCP
- [ ] 4주차: LoRA 파인튜닝
