# arch-decisions.md — 아키텍처 결정

> **문서 상태: v0.2** — 2026-12-17 (ADR-013~016 채택, 3단계 스켈레톤 반영)
> 입력: [domain-context.md](domain-context.md). 1부는 목표 구조, 2부는 결정 기록(ADR)이다.
> ADR-001~012는 1~4주차에 이미 내린 결정을 근거 수치와 함께 **사후 기록**한 것이고, ADR-013~016은 **새 제안**이다.

# 1부. 목표 구조

## 1.1 레이어 규칙

BC마다 세 레이어로 나누고, **의존은 바깥 → 안쪽 한 방향**만 허용한다.

```
adapter  ──▶  application  ──▶  domain
(입출력)       (유스케이스 흐름)     (규칙, 순수 코드)
```

| 레이어 | 넣는 것 | 넣으면 안 되는 것 |
|---|---|---|
| domain | 값 객체, 애그리거트, 도메인 서비스, 불변식 | `requests`, `qdrant_client`, `langgraph`, 파일 입출력, LLM 호출 |
| application | 유스케이스 하나 = 함수/클래스 하나, 포트(인터페이스) 정의 | 특정 기술 이름 (Ollama, Qdrant, Streamlit) |
| adapter | Ollama 클라이언트, Qdrant 색인, HWP 파서, MCP·Streamlit·CLI 진입점 | 업무 규칙 (금액, 출장 구분) |

BC 사이 호출은 상대 BC의 **application 레이어 공개 함수**로만 한다 (다른 BC의 domain 내부를 직접 import 금지).

## 1.2 목표 패키지 구조

```
src/regulation_agent/
├── shared/
│   └── config.py            # OLLAMA 주소, 모델 이름, 경로 (ADR-014)
├── travel/                  # BC-1 여비 산정
│   ├── domain/
│   │   ├── model.py         # Grade, Region, TripType, TripRequest(불변식), Line, TravelResult
│   │   ├── rates.py         # RateTable: 별표 금액 + 규정 개정일 (I-08)
│   │   └── rules.py         # classify(), calculate()
│   └── application/
│       └── service.py       # calculate_travel_expense(): 기본값(BR-11, BR-12) 적용 → domain 호출
├── knowledge/               # BC-2 규정 지식
│   ├── domain/
│   │   └── model.py         # Article, Citation, parse_citations(), verify_citations()
│   ├── application/
│   │   ├── ports.py         # ArticleIndex(검색 포트)
│   │   └── service.py       # search_regulation(): 검색 + 별표 참조 확장
│   └── adapter/
│       ├── qdrant_index.py  # ArticleIndex 구현 (bge-m3)
│       └── bm25_index.py
├── ingestion/               # BC-4 규정 수집
│   ├── domain/chunking.py
│   └── adapter/{alio.py, hwp.py}
├── conversation/            # BC-3 상담 대화
│   ├── domain/
│   │   ├── scope.py         # ScopePolicy: 범위 5종, 거절 문구 (I-06)
│   │   └── answer_check.py  # 합계 검사 규칙
│   ├── application/
│   │   ├── tool_catalog.py  # 도구 계약 단일 출처 (ADR-013)
│   │   ├── tool_executor.py # ACL: LLM 인자 → 도메인 값 (현재 _run_tool)
│   │   └── agent.py         # LangGraph 그래프 (llm → tools → check)
│   └── adapter/
│       └── ollama_chat.py   # ChatModel 포트 구현
└── channels/                # 입력 채널 (BC 아님)
    ├── mcp_server.py
    ├── cli.py
    └── streamlit_app.py

lab/                         # BC-5 모델 실험 (패키지 밖, 제품 의존 금지 방향)
├── eval/  bench/  data_gen/  notebooks/
```

## 1.3 현재 → 목표 대응

| 현재 | 목표 | 비고 |
|---|---|---|
| `tools/travel.py` 상수 | `travel/domain/rates.py` | 개정일 필드 추가 |
| `tools/travel.py` `Line`, `TravelResult` | `travel/domain/model.py` | |
| `tools/travel.py` `classify`, `calculate` | `travel/domain/rules.py` | I-01, I-05 수정 |
| `agent._run_tool`의 기본값·`area` 변환 | `conversation/application/tool_executor.py` + 기본값은 `travel/application/service.py` | I-03: MCP와 공유 |
| `agent.TOOLS` + `mcp_server` 시그니처 | `conversation/application/tool_catalog.py` | ADR-013 |
| `agent.SYSTEM`, `SHORT_SYSTEM`, `REFUSAL` | `conversation/domain/scope.py` + 프롬프트 파일 | |
| `agent.py` (손 루프) | 보관 (`lab/` 또는 삭제) | ADR-007: LangGraph가 기준 구현 |
| `agent_graph.py` | `conversation/application/agent.py` | |
| `retrieve.py` 검색 부분 | `knowledge/adapter/qdrant_index.py`, `bm25_index.py` | |
| `retrieve.py` 색인 생성 | `ingestion` 쪽 스크립트 | |
| `rag.py` `parse_citations`, 인용 검사 | `knowledge/domain/model.py` | I-07 |
| `rag.py` RAG 답변 생성 | `lab/` (2주차 실험용, 제품 경로 아님) | |
| `tools/search.py` | `knowledge/application/service.py` | |
| `hwp.py`, `chunk.py` | `ingestion/` | |
| `mcp_server.py`, `app/streamlit_app.py`, `scripts/ask.py` | `channels/` | |
| `bench/`, `eval/`, `scripts/make_*`, `check_sft.py`, `notebooks/` | `lab/` | |
| 빈 폴더 `agent/`, `rag/`, `finetune/` | 삭제 | |

## 1.4 이동 전 의존 위반 (3단계에서 모두 해소)

| 위반 | 위치 |
|---|---|
| 여러 모듈이 검색 모듈에서 설정값을 가져옴 | `agent.py`, `agent_graph.py`, `rag.py`, `app/streamlit_app.py`, `bench/rag_bench.py`, `scripts/make_search_data.py`의 `from .retrieve import OLLAMA` |
| 다른 모듈이 비공개 함수에 의존 | `agent_graph.py`, `scripts/make_sft_data.py`, `scripts/check_sft.py`, `bench/agent_eval.py`의 `_run_tool` |
| 실험 코드(BC-5)가 제품 내부를 직접 import | `make_search_data.py`가 `rag._base_id` 사용 |
| 계약 중복 | `TOOLS` vs `mcp_server` 시그니처, `REFUSAL` 2곳 (`agent.py` 프롬프트, `make_sft_data.py`), 인용 검사 로직 2곳 (`rag.py`, `check_sft.py`) |

## 1.5 3단계 결과 — 실제 구조와 계획과 다른 점

구조도: [skeleton.puml](skeleton.puml) (패키지 의존, 도메인 모델 두 장)

| 계획 | 실제 | 이유 |
|---|---|---|
| application이 포트로 adapter를 받는다 | **`bootstrap.py`(조립 지점)** 하나만 adapter를 만들고, application은 `bootstrap.regulation_search()`, `bootstrap.chat_model()`로 받는다 | 의존성 주입 프레임워크 없이 규칙을 지키는 가장 작은 방법 |
| `lab/` 을 저장소 루트로 | 저장소 루트의 `bench/`, `eval/`, `notebooks/`, `scripts/make_*`는 **그대로**, 패키지에서 import해야 하는 실험 코드만 `regulation_agent/lab/`(2주차 RAG 답변기) | 지난 리포트·결과 파일·학습 노트북이 가리키는 경로를 깨지 않기 위해 |
| `knowledge/adapter/qdrant_index.py`, `bm25_index.py` | `knowledge/adapter/searcher.py` 하나 (Qdrant + BM25 + 혼합) | 2주차 비교 실험을 한 클래스로 만든 구조를 유지. 4단계에서 필요하면 나눈다 |
| ALIO 수집 어댑터 | `scripts/fetch_alio.py` 그대로 | 규정 개정 때만 쓰는 일회성 스크립트 |
| 손 루프 에이전트 보관/삭제 | `conversation/application/loop_agent.py`로 유지 | `bench/agent_eval.py`가 이 구현으로 평가한다 (긴/짧은 프롬프트 전환). 기준 구현은 LangGraph |
| — | **호환 진입점** `regulation_agent/mcp_server.py`, `app/streamlit_app.py` | 3주차 문서의 MCP 등록 명령과 실행 명령을 그대로 쓰기 위해 |
| — | 거절 문구를 `conversation/domain/scope.py`로 통합 (I-06 해결) | `make_sft_data.py`가 같은 상수를 import |

**동작 불변 확인** (이동 전과 비교)
- 기존 테스트 19개 통과, `features/travel_expense.feature` 대조 39/40 (실패 1건은 원래 버그 I-01)
- LLM 도구 스키마·시스템 프롬프트·MCP 도구 스키마: 이동 전 스냅샷과 글자 단위로 같음 → `tests/test_contracts.py`로 고정
- 조항 청킹 결과(`chunks.jsonl`)와 학습 데이터 생성 결과(`calc.jsonl`): 바이트 단위로 같음
- MCP 점검(`scripts/mcp_smoke.py`) 출력: 로그 시각 외 같음
- 실제 모델 실행: CLI·LangGraph 에이전트 모두 도구 호출·답변 정상

**레이어 규칙 자동 검사**: `tests/test_architecture.py` (domain에 기술 라이브러리 금지, application의 adapter 직접 import 금지, 다른 BC는 application만, 제품 코드의 lab import 금지, 비공개 이름 import 금지). 일부러 위반을 넣어 실패하는 것을 확인했다.

## 1.6 6주차 — 학습 파이프라인 구조 (BC-5)

```
src/regulation_agent/lab/pipeline/
├── domain/
│   ├── run.py          # RunId, Fingerprint, Stage, StageRecord, TrainingRun(INV-P1~P4)
│   ├── metrics.py      # EvalMetrics, RegressionGate, Comparison
│   └── diagnosis.py    # FailureDiagnosis, QuotaPolicy, redact
├── application/
│   ├── ports.py        # TrainingPlatform, ModelRuntime, Evaluator, ModelRegistry, RunStore, Waiter
│   ├── run_pipeline.py # 단계 순서대로 실행, 완료 단계 건너뜀, 실패 시 진단 후 멈춤
│   └── publish.py      # 검문 확인 → 업로드 (기본 비공개)
├── adapter/
│   ├── kaggle.py       # TrainingPlatform (데이터셋 버전, kernels push/status/output, quota)
│   ├── ollama.py       # ModelRuntime (scripts/import_gguf.py 로직을 옮김)
│   ├── evaluator.py    # Evaluator (bench/agent_eval.py를 별도 프로세스로 실행, 결과 JSON 읽기)
│   ├── huggingface.py  # ModelRegistry (scripts/upload_hf.py 로직을 옮김)
│   └── run_store.py    # RunStore (runs/<id>/run.json)
├── notebook.py         # 노트북 만들기 (notebooks/build_notebook.py 셀 재사용 + 실행 ID·지문 주입)
└── __main__.py         # 진입점: run / status / publish
```

- 실행: `uv run python -m regulation_agent.lab.pipeline run --name ko-toolcall-4b --version v2`
- 결과 위치: `runs/<실행ID>/` (gitignore — 모델 파일이 커서). 평가 결과·비교 리포트는 지금처럼 `bench/results/`에도 복사해 커밋한다.
- 이전 공개 모델 기준: `hf/<모델>/release.json` (버전, HF 커밋, 평가 결과 파일 경로) — 공개할 때 갱신.
- `scripts/import_gguf.py`, `scripts/upload_hf.py`는 어댑터를 부르는 얇은 래퍼로 남긴다 (4·5주차 문서의 명령 유지).
- 레이어 검사(`tests/test_architecture.py`)를 이 패키지에도 적용: domain은 `subprocess`·`requests`·`kaggle`·`huggingface_hub` 금지.

---

# 2부. 결정 기록 (ADR)

형식: **상태** · 맥락 · 결정 · 결과(좋은 점 / 대가). 상태는 `채택`, `제안`, `대체됨` 중 하나.

### ADR-001 금액은 LLM이 아니라 결정적 계산기로 낸다 — 채택 (3주차)
- **맥락**: 2주차 RAG에서 4B 모델이 긴 조항 속 비슷한 숫자(7일/10일 등)를 헷갈렸다. 금액은 틀리면 안 된다.
- **결정**: 여비 규칙은 코드(BC-1)로 고정하고 LLM은 "언제, 어떤 인자로 부를지"만 판단한다.
- **결과**: 금액 정확도가 인자 추출 정확도로 환원된다. 대가: 규정 개정 때 코드 상수를 직접 고쳐야 한다 (→ ADR-016).

### ADR-002 모든 추론은 로컬 Ollama, 주소는 `127.0.0.1` — 채택 (1~2주차)
- **맥락**: 개인 학습 예산(월 10만원 이하), 질문 내용이 PC 밖으로 나가면 안 됨(NFR-01). Windows에서 `localhost`는 IPv6를 먼저 시도해 요청마다 2초 지연.
- **결정**: Ollama 로컬 실행. 주소는 `http://127.0.0.1:11434`, 서버류(Streamlit)도 127.0.0.1에만 바인딩.
- **결과**: 요청 2.1초 → 0.05초. 대가: GTX 1070 8GB 안에서 모델 크기 제한 (4B 중심).

### ADR-003 HWP는 직접 파싱한다 (olefile) — 채택 (2주차)
- **맥락**: 공공기관 규정 원문이 HWP. 별표(표)에 금액이 있어 표 내용을 잃으면 안 된다. 별표 표기가 `[별표1]`/`〔별표5〕` 두 가지.
- **결정**: olefile로 레코드를 직접 읽어 문단·표를 텍스트로 추출, 조항·별표 단위로 청킹 (최대 1,200자).
- **결과**: 외부 변환 도구 없이 동작. 대가: HWPX·PDF는 아직 미지원.

### ADR-004 검색은 bge-m3 벡터 검색 + 별표 참조 확장 — 채택 (2주차)
- **맥락**: 골든셋 38문항 비교 — BM25 Hit@3 66%, **bge-m3 92%**, 같은 비중 혼합(RRF) 79%. 조항이 금액을 별표로 미루면 답을 못 찾음.
- **결정**: 벡터 검색 상위 3개. 조항 본문에 "별표N"이 있으면 같은 규정의 별표를 근거에 추가.
- **결과**: RAG 정답률 74%, 지어낸 인용 0%. 대가: 질문당 48ms 임베딩 호출, 혼합 검색 가중치는 숙제.

### ADR-005 벡터 저장소는 Qdrant 로컬 모드 — 채택 (2주차)
- **맥락**: 서버 설치 없이 파일로 쓰고 싶다. 조항 수가 수백 개 수준.
- **결정**: `QdrantClient(path=data/index/qdrant)`.
- **결과**: 설치 불필요. 대가: **한 프로세스만 열 수 있어** Streamlit·MCP 서버·벤치를 동시에 띄울 수 없다. 동시 사용이 필요해지면 Qdrant 서버 모드로 바꾼다.

### ADR-006 도구 인자에 불리언 대신 한국어 선택지를 쓴다 — 채택 (3주차)
- **맥락**: 4B 모델이 `same_city: true/false`를 자주 틀림 (시내 외근을 시외로 계산).
- **결정**: LLM에게는 `area: "시내" | "시외"` 선택지를 주고, 코드(ACL)에서 `same_city`로 변환. 직급·지역도 선택지로 제한.
- **결과**: 해당 오류 해소. 대가: 도구 이름과 도메인 이름이 달라 번역층이 필요 (domain-context 보편 언어 표 참고).

### ADR-007 에이전트 기준 구현은 LangGraph — 채택 (3주차)
- **맥락**: 손으로 만든 루프와 LangGraph 버전이 평가에서 같은 점수 (도구 선택 9/10, 금액 9/10). 프레임워크는 정확도를 바꾸지 않았다.
- **결정**: 대화 기억(thread 체크포인트)과 검사 노드를 구조로 표현할 수 있는 LangGraph를 기준으로 하고, 손 루프는 학습용으로만 남긴다.
- **결과**: 후속 질문(UC-02)과 금액 검사(UC-05)가 노드로 분리됨. 대가: 상태에 사용자 정의 클래스를 넣으면 직렬화 경고 → dict만 넣는다.

### ADR-008 답변 금액 검사는 최대 1회 재작성 — 채택 (3주차)
- **맥락**: 계산기가 맞아도 LLM이 답 문장에서 금액을 틀리게 옮기는 경우가 있다.
- **결정**: 답에 계산기 합계가 없으면 한 번만 다시 쓰게 한다.
- **결과**: 무한 루프 없음, 응답 시간 상한 유지. 대가: 두 번째도 틀리면 틀린 답이 나간다 (평가셋으로 측정).

### ADR-009 외부 연동은 MCP(stdio), 도구는 읽기 전용 — 채택 (3주차)
- **맥락**: Claude Desktop 같은 앱이 도구를 직접 쓰게 하고 싶다. 쓰기 작업은 없다.
- **결정**: `mcp` 2.x `MCPServer`, stdio 전송, 도구 2개 + 자료 1개, `readOnlyHint=True`. 서버 안에서 `print()` 금지 (stdio 오염).
- **결과**: 상담 대화를 거치지 않고 BC-1·BC-2를 공개. 대가: 도구 스키마가 에이전트와 따로 정의됨 (→ ADR-013).

### ADR-010 화면은 Streamlit, 127.0.0.1 바인딩 — 채택 (3주차)
- **맥락**: 빠르게 시연 가능한 대화 화면 필요. 기본 설정은 같은 네트워크에 공개된다.
- **결정**: Streamlit + `--server.address 127.0.0.1`, 도구 단계를 접이식으로 표시.
- **결과**: 하루 만에 시연 화면. 대가: Qdrant 잠금 때문에 화면을 켠 채 벤치를 돌릴 수 없다 (ADR-005).

### ADR-011 긴 규칙 프롬프트 대신 짧은 프롬프트 + QLoRA 파인튜닝 — 채택 (4주차)
- **맥락**: 규칙을 프롬프트에 더할 때마다 다른 문항이 깨짐 (두더지 잡기). 기준선: 긴 프롬프트는 범위 안 질문 7개를 거절, 짧은 프롬프트는 거절 0%.
- **결정**: 짧은 시스템 프롬프트를 고정하고, 행동은 학습 데이터로 가르친다 (Kaggle T4, Qwen3-4B-Instruct-2507, LoRA r=16).
- **결과**: 프롬프트 의존 감소 기대 (평가 대기). 대가: **도구 스키마·프롬프트를 바꾸면 데이터 재생성과 재학습이 필요** (BC-5가 순응자).

### ADR-012 학습 정답은 계산기로 만들고, 평가셋은 격리한다 — 채택 (4주차)
- **맥락**: 사람이 1,000건 넘는 정답을 쓰기 어렵고, 평가셋과 비슷한 문장이 섞이면 점수가 부풀려진다.
- **결정**: 인자를 먼저 뽑고 질문을 생성 → 정답이 구조적으로 맞음. 규정 질의는 8B 교사 답변 + 인용 검증. 평가셋 정답 조항 11개는 홀드아웃, 글자 2개 단위 유사도 0.45 초과 문장은 제외.
- **결과**: 오류 0건, 유출 0건. 대가: 계산기 버그는 학습 데이터에도 그대로 들어간다 (I-01은 해당 조합이 0건이라 영향 없음 확인).

### ADR-013 도구 계약을 한 곳에서 정의한다 — 채택 (2026-12-17)
- **맥락**: I-03. `agent.TOOLS`(JSON 스키마)와 `mcp_server` 함수 시그니처가 따로 있고, MCP는 `grade`·`round_trip_km`가 필수, 에이전트는 기본값을 채운다.
- **결정안**: `conversation/application/tool_catalog.py`에 도구 이름·설명·인자(선택지 포함)를 한 번 정의하고, Ollama용 JSON 스키마와 MCP 시그니처를 여기서 만든다. 기본값(BR-11, BR-12)은 `travel/application/service.py` 한 곳에서 적용.
- **결과(예상)**: 채널별 동작 차이 제거. 대가: **스키마 문자열이 바뀌면 학습 데이터와 어긋남** → 스키마 JSON이 지금과 글자 단위로 같게 나오는지 테스트로 고정한다.

### ADR-014 설정은 `shared/config.py`로 — 채택 (2026-12-17)
- **맥락**: `OLLAMA` 주소가 검색 모듈(`retrieve.py`)에 있어 상담 대화·화면이 검색 모듈에 의존.
- **결정안**: 주소·모델 이름·경로를 `shared/config.py`에 두고 환경 변수로 덮어쓸 수 있게 한다.
- **결과(예상)**: 파인튜닝 모델(`ko-toolcall-4b`)로 바꿀 때 코드 수정 없이 설정만 변경.

### ADR-015 LLM 동작은 시나리오 단위 성공/실패가 아니라 묶음 통과율로 판정 — 채택 (2026-12-17)
- **맥락**: 같은 프롬프트·temperature 0에서도 실행마다 1문항 정도 흔들린다.
- **결정안**: `@결정적` 시나리오는 pytest에서 100% 통과 필수. `@llm @평가셋` 시나리오는 `bench/agent_eval.py` 결과의 통과율이 UC명세서 7절 목표 이상이면 통과.
- **결과(예상)**: CI가 LLM 흔들림으로 깨지지 않음. 대가: 개별 문항 퇴행은 리포트를 봐야 안다.

### ADR-016 여비 기준표에 규정 개정일을 붙인다 — 채택 (2026-12-17)
- **맥락**: I-08. 상수만 있어 어느 개정 기준인지 코드에서 알 수 없다.
- **결정안**: `RateTable(revised="2026.11.23", source=...)`. 계산 결과에 "여비규정(2026.11.23 개정) 기준"을 표시.
- **결과(예상)**: 개정 후 오래된 기준으로 계산하는 일을 사용자가 알아챌 수 있다.

### ADR-017 학습 파이프라인은 BC-5 안의 헥사고날 패키지, 외부 서비스는 포트 뒤 — 채택 (6주차)
- **맥락**: UC-08. Kaggle·Ollama·HF는 느리고(학습 5시간) 돈·할당량이 걸려 테스트에서 실제로 부를 수 없다.
- **결정**: `lab/pipeline`에 domain/application/adapter를 두고 외부 4곳(Kaggle, Ollama, 평가, HF)과 저장·대기를 포트로 뺀다. 시나리오 UC-08-S01~S10은 가짜 어댑터로 결정적으로 검증한다.
- **결과**: 실제 서비스 없이 실패 경로(메모리 부족, 템플릿 불일치, 회귀)를 모두 시험할 수 있다. 대가: 가짜와 실제가 다르게 동작할 위험 → 실제 1회 실행(2차 학습)으로 확인한다.

### ADR-018 실행 상태는 `run.json` 하나에 단계별로 기록하고, 다시 시작하면 이어서 한다 — 채택 (6주차)
- **맥락**: 4주차에 학습 284분 뒤 합치기에서 실패했다. 처음부터 다시 돌리면 GPU 5시간을 또 쓴다.
- **결정**: 단계마다 끝날 때 `run.json`을 저장한다. 같은 실행 ID로 다시 시작하면 완료 단계는 건너뛴다 (INV-P2). 학습은 끝났는데 GGUF가 없으면 합치기 전용 노트북으로 잇는다 (UC-08 5b).
- **결과**: 중간 실패 비용이 그 단계만큼으로 줄어든다. 대가: 단계 사이 계약(어떤 파일이 어디에 있어야 하는지)을 지켜야 한다.

### ADR-019 기다리기는 파이프라인 프로세스가 스스로 한다 — 채택 (6주차)
- **맥락**: 4주차에 Claude가 Kaggle 상태를 자주 확인해 토큰이 빨리 늘었다 (사용자 지적).
- **결정**: 파이프라인이 10분 간격으로 Kaggle 상태를 직접 확인한다. Claude는 파이프라인을 백그라운드 프로세스로 시작하고, 프로세스가 끝났다는 알림만 받는다.
- **결과**: 학습 대기 중 Claude 토큰 사용 0. 대가: 대기 중 진행 상황은 `pipeline status` 또는 로그 파일로 사람이 직접 본다.

### ADR-020 공개는 회귀 검문을 통과한 실행만, 별도 명령으로, 기본 비공개 — 채택 (6주차)
- **맥락**: 외부 공개는 되돌리기 어렵고, 평가셋 40문항은 실행마다 1~2문항 흔들린다.
- **결정**: 검문 기준 = 지표별 5%p 넘는 하락 금지, 범위 밖 거절 100% 유지. `run`은 리포트까지만, `publish`는 사람이 리포트를 본 뒤 실행. 기본 비공개, `--public`·`--force`는 명시할 때만이며 실행 기록에 남는다.
- **결과**: 나빠진 모델이 실수로 공개되지 않는다. 대가: 공개마다 사람 확인 한 번이 필요하다.

### ADR-021 Kaggle은 공식 `kaggle` 패키지(1.8 이상, API 토큰)로, 데이터 지문으로 버전을 묶는다 — 채택 (6주차)
- **맥락**: 4주차에는 데이터셋·노트북을 화면에서 손으로 올렸고, 어떤 데이터로 학습했는지 노트북 안 SHA 상수로만 알 수 있었다.
- **결정**: `kaggle`·`six`를 개발 의존성으로 추가하고 `.env`의 `KAGGLE_API_TOKEN`을 쓴다. 데이터 지문을 데이터셋 버전 메모, 노트북 상수, `run.json` 세 곳에 같은 값으로 남긴다. 데이터셋은 항상 비공개.
- **결과**: 모델 → 실행 기록 → 데이터 버전을 거꾸로 따라갈 수 있다 (재현성). 대가: Kaggle API 변경에 어댑터가 영향을 받는다.

### ADR-022 학습·합치기·GGUF를 노트북 하나에서, 실패하면 합치기 전용 노트북으로 — 채택 (6주차)
- **맥락**: 4주차 V3 실패 원인(torchao 충돌)은 고쳤다. 노트북을 둘로 나누면 매번 Kaggle 실행이 2번(입력 연결 포함) 필요하다.
- **결정**: 기본은 한 노트북. 결과에 어댑터만 있고 GGUF가 없으면 파이프라인이 기존 `week4_merge_gguf` 구조의 합치기 노트북을 자동 실행한다 (UC-08-S05).
- **결과**: 정상 경로는 실행 1번. 대가: 합치기 단계 실패 시 GPU 노트북 출력이 다음 노트북 입력이 되도록 연결해야 한다.

## 3. 다음 단계로 넘기는 것

- **3단계 (스켈레톤)**: 1.2 구조대로 빈 패키지·클래스를 만들고, 1.3 대응표로 기존 코드를 옮긴다. 동작은 바꾸지 않는다 (기존 테스트 19개와 `check_feature` 39/40 유지).
- **4단계 (BC 구현)**: 순서는 여비 산정 → 규정 지식 → 상담 대화. I-01, I-05, ADR-013, ADR-016을 반영한다.
- 결정 필요: I-02(임원 식비 인자 추가 여부).
- 진행 상황 (4단계 후):
  - ADR-013: 도구 목록은 `tool_catalog.py` 한 곳, 기본값(BR-12)은 `travel/application/service.py` 한 곳. **LLM용 JSON 스키마와 MCP 시그니처를 하나에서 생성하는 것은 하지 않았다** — LLM 스키마 문자열이 학습 데이터와 글자 단위로 같아야 해서, 생성기를 끼우면 미세한 차이(설명 문구·순서)가 생길 위험이 이득보다 크다. 두 스키마는 각각 스냅샷 테스트로 고정.
  - ADR-014: 구현 (`shared/config.py`).
  - ADR-015: 5단계에서 구현. `@llm` 시나리오는 `pytest tests/acceptance --llm`이 최근 평가 결과(JSON)로 판정 (5절).
  - ADR-016: `rates.REVISED`, `TravelResult.revised`. 도구 결과 문장(`to_text`)에는 넣지 않았다 — 학습 데이터의 도구 결과 문장을 바꾸지 않기 위해.

## 4. 4단계 결과 (Wave 순서: 여비 산정 → 규정 지식 → 상담 대화)

| Wave | 레이어 | 변경 | 검문 |
|---|---|---|---|
| 1 여비 산정 | domain | `TripRequest` 값 객체와 불변식(I-05), 공용차 숙박출장 운임 미지급(I-01), `revised`(ADR-016) | 테스트 157개, 시나리오 대조 **40/40** (전 39/40) |
| 1 여비 산정 | application | `calculate_travel_expense`가 기본 거리 적용(I-03) → 도구 실행부·MCP가 공유 | MCP 스냅샷 의도적 갱신 (거리 인자 선택 항목) |
| 1 여비 산정 | — | 학습 데이터 재생성 | `calc.jsonl`, `train.jsonl`, `val.jsonl` 바이트 동일 → Kaggle 재업로드 불필요 |
| 2 규정 지식 | domain | 인용 검증 하나로 (`invalid_citations`, `article_ids_in_text`), `check_sft.py`도 사용 (I-07) | 테스트 160개, 학습 데이터 검사 오류 0 |
| 3 상담 대화 | domain | 금액 검사를 숫자 경계 비교로 (`mentions_amount`, I-09), 평가 스크립트도 같은 함수 | 테스트 167개 |

## 5. 5단계 결과 — 시나리오 1개 = 테스트 1개, 추적성

| 항목 | 내용 |
|---|---|
| 도구 | pytest-bdd 9 (`# language: ko` 그대로 읽음). `features/*.feature`를 고치지 않고 실행 |
| 위치 | `tests/acceptance/test_uc0N_*.py` (UC마다 1파일), 공통 단계는 `conftest.py` |
| 시나리오 ID | 태그 `@UC-xx-Syy` → pytest 마커 `scenario` → JUnit 속성. 테스트 함수 이름은 시나리오 제목 |
| 결정적 시나리오 (28개) | 코드를 직접 실행. UC-06은 실제 MCP 클라이언트로 stdio 서버 접속. **28/28 통과** |
| LLM 시나리오 (12개) | 모델을 부르지 않고 `bench/agent_eval.py`가 남긴 문항별 JSON으로 판정 (ADR-015). 기본 실행에서는 건너뛰고 `--llm`으로 판정. 기본 모델 기준 5/12 — 파인튜닝 목표 |
| 수동 (1개) | UC-03-S03 "답이 없으면 지어내지 않는다": 평가셋에 문항이 없어 `@수동` |
| 추적성 검사 | `tests/test_traceability.py`: 모든 .feature가 테스트에 연결, ID 하나·중복 없음·UC 일치, UC명세서의 UC마다 시나리오 존재 |
| 추적성 표 | `scripts/make_traceability.py` → `docs/requirements/추적성.md` (UC → 시나리오 → 테스트 → 결과) |
| 검증 | 시나리오의 금액·문구를 일부러 틀린 사본으로 돌려 바꾼 개수만큼 정확히 실패하는 것을 확인 (UC-01 20건, UC-05·06 5건) |

- 기존 단위 테스트(`tests/test_*.py`)는 그대로 둔다. 시나리오가 "무엇을" 보장하는지, 단위 테스트는 경계값·불변식 같은 "어떻게"를 본다.
- 파인튜닝 모델이 나오면 `bench/agent_eval.py --model ko-toolcall-4b --prompt short` → `make_traceability.py` 한 번으로 LLM 시나리오 통과 변화를 같은 표에서 본다.


## 6. 6주차 결과 — 학습 파이프라인 (UC-08, 2026-12-19)

| 항목 | 내용 |
|---|---|
| 코드 | `src/regulation_agent/lab/pipeline/` domain 3 · application 3 · adapter 7 파일 (1.6 구조 그대로) |
| 시나리오 | `tests/acceptance/test_uc08_pipeline.py` — UC-08-S01~S10 **10/10 통과** (가짜 어댑터 + 실제 실행 기록 저장소) |
| 레이어 검사 | `tests/test_pipeline_layers.py` — domain은 표준 라이브러리만, application은 adapter 금지 |
| 전체 테스트 | 292 통과, 27 건너뜀 (결정적 시나리오 38/38) |
| 실제 서비스 연기 확인 (읽기만) | Kaggle 남은 GPU 24.84시간 조회, 데이터셋 지문 조회(아직 없음 → 첫 실행 때 생성), 학습 데이터 검사 오류 0, 실행용 노트북 2종 생성(지문·GGUF 이름 주입 확인) |
| 기준 모델 | `hf/ko-toolcall-4b/release.json` = v1 평가 결과 (도구 95, 인자 75, 금액 83.3, 규정 60, 거절 100, 전체 80) |
| 남은 것 | 실제 1회 실행(2차 학습). **지금 데이터로 돌리면 v1과 같은 학습**이라, 약점(지역 분류·후속 질문·복무 과잉 거절)을 보강한 데이터를 먼저 만든다 (I-02·I-04 결정 필요) |

계획과 다른 점
- 기존 `scripts/import_gguf.py`, `scripts/upload_hf.py`는 아직 어댑터를 부르는 래퍼로 바꾸지 않았다 (동작 같음, 다음 정리 때).
- 데이터 지문은 파일별 sha256을 이름 순으로 합친 값. 노트북에는 파일별 값(`TRAIN_SHA`, `VAL_SHA`)을 넣는다 — 기존 노트북 검증 코드를 그대로 쓰기 위해.

### 6.1 첫 실제 실행 — 2차 학습 (ko-toolcall-4b v2, 2026-12-19~20)

| 항목 | 내용 |
|---|---|
| 데이터 | 1,473건 (학습 1,399 / 검증 74), 약점 보강: 큰 '기타' 도시 35%, 장기 파견 120, 공용차 25%, 후속 질문 300, 되묻기(I-04) 60, 거절 예시에서 건강 주제 제거 |
| 학습 | Kaggle T4 362분, 학습 1,376건 사용(길이 초과 23 제외), 최종 손실 0.0074, 검증 손실 0.0139 |
| 결과 | 전체 80% → 80% (모든 지표 동일). 좋아짐 V24, 나빠짐 V13. 회귀 검문 통과 |
| 판단 | 개선이 없어 **공개하지 않음** (공개 모델은 v1 유지) |

배운 것
- 파이프라인은 실제 서비스에서 끝까지 동작했다 (업로드 → 학습 → 내려받기 → 등록 → 평가 → 비교).
- 로컬 대기 프로세스가 2시간쯤에 종료 코드 4로 끊겼다. 재실행하면 대기 단계부터 이어서 진행되어 GPU 시간 손실은 없었다 (run.json 재개가 실제로 쓸모 있었음).
- 창원·포항 예시를 103건 넣어도 V09·V18은 그대로 광역시로 분류했다. **데이터 양만으로는 안 고쳐진다** → 평가 프롬프트의 지역 설명과 학습 프롬프트의 차이를 먼저 의심해야 한다 (미확인, 후속 과제).
- V15는 장기 파견 표시를 새로 맞혔지만 숙박비 인자를 빠뜨렸고, V20도 공용차일 때 숙박비를 빠뜨린다 — 인자 누락 패턴이 남아 있다.
