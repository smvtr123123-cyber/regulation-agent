# regulation-agent

공공기관 내부규정(ALIO)과 법령 API로 만든 **가상 회사의 업무지원 에이전트**.
혼자서 ML 엔지니어 · AI 엔지니어 · AI 에이전트 엔지니어 역할을 차례로 경험하기 위한 학습용 토이 프로젝트입니다.

처음 보는 용어(임베딩, RAG, LoRA, 양자화 …)는 [용어집](docs/glossary.md)에 정리돼 있습니다.

## 환경
- GPU: GTX 1070 8GB (로컬 추론은 Ollama), 파인튜닝은 Kaggle, vLLM 실습은 Modal
- Python 3.12 (uv로 관리)
- **베이스 모델(확정): `qwen3:4b-instruct`** (Q4_K_M, Qwen3-4B-Instruct-2507) — 근거: [1주차 벤치마크 리포트](docs/week1-benchmark.md)
- 모델 저장 위치: `D:\ollama\models` (환경변수 `OLLAMA_MODELS`)
- 그 밖의 모델: `bge-m3` (임베딩), 비교용 `qwen3:4b`(Thinking-2507), `gemma4:e2b`
  - 주의: Ollama의 `qwen3:4b` 태그는 항상 생각하는 Thinking-2507 버전이라 `think=false`가 듣지 않음

## Day 1 측정 결과 (GTX 1070, Q4_K_M, num_ctx 4096)
| 모델 | tok/s | warm TTFT | 5문장 답변 토큰 수 |
|---|---|---|---|
| qwen3:4b-instruct | 44.1 | 0.03s | 약 200 |
| qwen3:4b (Thinking) | 42.5 | 0.03s | 1,600~2,400 (생각 과정 포함) |
| gemma4:e2b | 59.8 | 0.04s | 약 170 |

- 다른 모델이 GPU에 남아 있으면 속도가 44 → 25 tok/s로 떨어짐 → 벤치마크 전에 모든 모델을 내리도록 수정

## Day 2~3 요약 (자세한 내용은 [리포트](docs/week1-benchmark.md))
- 크기 × 양자화 × 문맥(2k/8k) 5개 모델 모두 8GB VRAM에 적재. 8k 문맥에서 4B는 첫 응답까지 약 10초
- 규정 없이 물으면 정확도 7~20% (출처까지 지어냄) → 규정을 넣어 주면 95~100% → RAG 필수
- 1.7B는 함정 질문에 지어내기·조항 인용 누락 → 4주차 파인튜닝 목표

## 폴더 구조
개발 절차와 설계 문서: [UC명세서](docs/requirements/UC명세서.md) → [시나리오](features/) → [도메인 모델](docs/design/domain-context.md) → [아키텍처 결정](docs/design/arch-decisions.md) → [구조도](docs/design/skeleton.puml) → [추적성 표](docs/requirements/추적성.md)

| 위치 | 내용 |
|---|---|
| `src/regulation_agent/travel/` | BC-1 여비 산정: 기준표·계산 규칙 (순수 코드) |
| `src/regulation_agent/knowledge/` | BC-2 규정 지식: 조항 검색(bge-m3 + Qdrant), 별표 확장, 인용 검증 |
| `src/regulation_agent/conversation/` | BC-3 상담 대화: 도구 목록·실행부, LangGraph 에이전트, 금액 검사, Ollama 호출 |
| `src/regulation_agent/ingestion/` | BC-4 규정 수집: HWP 파싱, 조항 청킹 |
| `src/regulation_agent/channels/` | 입력 채널: MCP 서버, Streamlit 화면, CLI |
| `src/regulation_agent/lab/`, `bench/`, `eval/`, `notebooks/`, `scripts/make_*` | BC-5 모델 실험: 평가셋, 벤치마크, 학습 데이터 생성, Kaggle 노트북 |
| `features/` | Gherkin 시나리오 (UC별 수용 기준) |
| `tests/` | 단위 테스트, 레이어 규칙 검사, 도구 계약 스냅샷, 추적성 검사 |
| `tests/acceptance/` | 인수 테스트: `features/`의 시나리오를 pytest-bdd로 그대로 실행 (시나리오 1개 = 테스트 1개) |
| `data/` | 규정 원문(`raw/`)·가공본(`processed/`)·색인(`index/`)·학습 데이터(`sft/`)는 git 제외, 출처 목록 `sources.csv`만 공개 |

## 실행
```powershell
uv sync
uv run bench/hello_bench.py      # Day 1: 모델별 속도
uv run bench/matrix_bench.py     # Day 2: 크기·양자화·문맥별 속도·VRAM
uv run scripts/fetch_law.py      # 법령 원문 받기 (data/raw/law/)
uv run bench/quality_bench.py    # Day 3: 답변 품질 (중단 시 --resume <csv>)
uv run scripts/fetch_alio.py     # 2주차: ALIO 내부규정 받기 + data/sources.csv 출처 기록
uv run scripts/build_corpus.py   # 2주차: HWP → 텍스트(표 복원) → 조항 청크
uv run bench/retrieval_bench.py  # 2주차: 검색 방식별 Hit@k
uv run bench/rag_bench.py        # 2주차: 규정 없이 vs RAG 답변 + LLM 심판 채점
uv run pytest                    # 단위·인수(결정적 시나리오)·레이어 규칙·도구 계약·추적성 테스트
uv run pytest tests/acceptance --llm  # LLM 시나리오를 최근 평가 결과로 판정 (먼저 bench/agent_eval.py)
uv run scripts/make_traceability.py   # 추적성 표 docs/requirements/추적성.md 갱신
uv run scripts/ask.py "부산 2박 3일 출장 여비 얼마야?"  # 3주차: 에이전트에게 질문
uv run scripts/mcp_smoke.py       # 3주차: MCP 서버 접속 시험
uv run streamlit run app/streamlit_app.py --server.address 127.0.0.1  # 3주차: 채팅 화면
uv run bench/agent_bench.py --impl graph  # 3주차: 도구 선택·답 정확도 평가 (loop=직접 구현, graph=LangGraph)
```

## 진행 기록
- [x] Day 1: 환경 준비 (uv, Python 3.12, Ollama 모델), 첫 tok/s 측정
- [x] Day 2: 크기·양자화·문맥별 속도·VRAM 측정
- [x] Day 3: 법령 기반 평가셋(24문항)으로 품질 비교, 베이스 모델 확정
- [ ] Day 4: Modal vLLM 처리량 비교 (보류)
- [x] 1주차: 모델 벤치마크
- [x] 2주차 1: ALIO 규정 5개 수집(HWP), 표 복원, 조항 단위 청크 149개
- [x] 2주차 2: bge-m3 + Qdrant 검색, 골든셋 38문항 — 벡터 Hit@3 92%, 키워드 66%, 혼합 79%
- [x] 2주차 3: 근거 인용 RAG + 별표 참조 확장 — 사람 채점 정답 74%, 지어낸 인용 0%, LLM 심판 신뢰도 검증 ([리포트](docs/week2-rag.md))
- [x] 2주차: 규정 RAG
- [x] 3주차 1: 여비 계산기 도구(테스트 15개) + 규정 검색 도구 + 직접 만든 에이전트 루프 — 도구 선택 90~100%, 답 정확도 90~100% ([리포트](docs/week3-agent.md))
- [x] 3주차 2: LangGraph 버전 — 정확도 동일, 대화 기억(체크포인터)·금액 검사 노드 추가 ([리포트](docs/week3-agent.md))
- [x] 3주차 3: MCP 서버 — 여비 계산·규정 검색 도구와 규정 목록 자료 공개, 표준 클라이언트로 접속 확인
- [x] 3주차 4: Streamlit 채팅 화면 — 대화 기억, 도구 사용 기록 펼쳐 보기, 규정 출처 표시
- [ ] 3주차: 에이전트 + MCP (남은 것: 법령 API 도구)
- [x] 4주차 1: 평가셋 v1(40문항)·학습 데이터 1,183건·학습 전 기준선 (짧은 프롬프트 답 60%) ([리포트](docs/week4-data.md))
- [x] 4주차 2: QLoRA 파인튜닝(Kaggle T4 284분) → `ko-toolcall-4b` — 답 정확도 60% → 80%, 인자 50% → 75%, 거절 0% → 100% ([리포트](docs/week4-training.md))
- [x] 5주차: Hugging Face 공개 — [smjeong88/ko-toolcall-4b](https://huggingface.co/smjeong88/ko-toolcall-4b) (`scripts/upload_hf.py`)
- [ ] 6주차: 학습 파이프라인(UC-08) — 데이터 검사 → Kaggle 학습 → 내려받기 → Ollama 등록 → 평가 → 비교·회귀 검문 → 공개를 명령 하나로 (`python -m regulation_agent.lab.pipeline`). 코드·시나리오 10/10 완료, 실제 2차 학습 실행 대기
