# domain-context.md — 도메인 모델 (DDD)

> **문서 상태: v0.2** — 2026-12-17 (4단계 반영)
> 입력: [UC명세서](../requirements/UC명세서.md), `features/*.feature`, 현재 코드.
> 이 문서는 **무엇이 어느 경계(Bounded Context, BC)에 속하는가**를 정한다. 코드 배치 방식은 [arch-decisions.md](arch-decisions.md)에서 정한다.

## 1. 도메인 분류

| 하위 도메인 | 종류 | 이유 |
|---|---|---|
| 여비 산정 | **핵심 (Core)** | 틀리면 안 되는 금액. 이 프로젝트가 LLM 대신 코드로 지키는 가치 |
| 상담 대화 | **핵심 (Core)** | 도구 선택·인자 추출·검사. 에이전트 엔지니어링의 중심이자 파인튜닝 대상 |
| 규정 지식 | 지원 (Supporting) | 조항 검색과 인용. 검색 품질이 답 품질을 좌우하지만 범용 기술 조합 |
| 규정 수집 | 일반 (Generic) | ALIO 다운로드·HWP 파싱·청킹. 규정 개정 때만 돈다 |
| 모델 실험 | 지원 (Supporting) | 평가셋·학습 데이터·학습·벤치. 제품 실행 경로 밖 |

## 2. Bounded Context

### BC-1 여비 산정 (Travel Expense) — 핵심

**책임**: 출장 조건 → 여비규정에 따른 항목별 금액·근거 조항·안내. **LLM·네트워크·파일을 모른다** (순수 계산).
**관련 UC**: UC-01 (BR-01 ~ BR-10, BR-14, BR-15)

| 모델 요소 | 종류 | 내용 | 현재 코드 |
|---|---|---|---|
| 출장 조건 (TripRequest) | 값 객체 | 직급, 왕복 거리, 당일 여부, 시내 여부, 시간, 일수, 박수, 지역, 숙박비, 미지출 박수, 공용차, 운임, 장기 체재, 임원 식비 | `travel/domain/model.py` `TripRequest` (불변식 검사) |
| 직급 (Grade) | 값 객체 | 임원 / 1급 / 2급이하 | `GRADES` 튜플 |
| 숙박 지역 (Region) | 값 객체 | 서울 / 광역시 / 기타 | `REGIONS` 튜플 |
| 출장 구분 (TripType) | 값 객체 | 시내출장 / 시외당일귀임 / 특별당일귀임 / 당일 국내여비 / 숙박출장 | `classify()`의 문자열 |
| 여비 명세 (TravelResult) | **애그리거트 루트** | 출장 구분 + 항목들 + 안내. 합계는 항목 합으로만 계산 | `TravelResult` |
| 여비 항목 (Line) | 값 객체 | 항목명, 금액, 근거 조항, 비고 | `Line` |
| 여비 기준표 (RateTable) | 값 객체 (정책) | 별표 금액·상한·감액률. 규정 개정일을 가진다 | `travel/domain/rates.py` 상수 + `REVISED`, 결과에 `TravelResult.revised` |
| 출장 구분 판정 | 도메인 서비스 | BR-01 | `classify()` |
| 여비 산정 | 도메인 서비스 | BR-02 ~ BR-10 | `calculate()` |

**불변식** (어기면 명세를 만들지 않는다)

| ID | 불변식 | 현재 |
|---|---|---|
| INV-1 | 합계 = 모든 항목 금액의 합 | 충족 (`total` 속성) |
| INV-2 | 모든 금액 항목에 근거 조항이 있다 | 충족 (테스트 있음) |
| INV-3 | 직급·지역은 정해진 값만 | 충족 (`TripRequest`) |
| INV-4 | 박수 ≤ 일수, 미지출 박수 ≤ 박수, 숙박출장이면 박수 ≥ 1 | 충족 (4단계, `TripRequest`) — 단 \"숙박출장이면 박수 ≥ 1\"은 넣지 않음: 박수 없이 숙박출장으로 부르면 일비·식비만 계산 |
| INV-5 | 숙박출장에 공용차량이면 운임 항목이 없다 (BR-05) | 충족 (4단계) |

### BC-2 규정 지식 (Regulation Knowledge) — 지원

**책임**: 질문 → 관련 조항 원문(별표 참조 포함). 인용이 실제 조항인지 확인.
**관련 UC**: UC-03

| 모델 요소 | 종류 | 내용 | 현재 코드 |
|---|---|---|---|
| 규정 (Regulation) | 엔티티 | 규정명, 개정일, 출처 URL | `data/sources.csv` 한 줄 |
| 조항 (Article) | 엔티티 | ID `규정명:제N조`/`규정명:별표N`, 제목, 본문 | `Chunk` (chunk.py), `Hit` (retrieve.py) |
| 인용 (Citation) | 값 객체 | `[규정명 제N조]` | `parse_citations()`, `CITE` 정규식 |
| 조항 검색 | 도메인 서비스 | 의미 검색 상위 k + 별표 참조 확장 | `Searcher.search` + `RegulationRAG.expand_refs` |
| 인용 검증 | 도메인 서비스 | 답변 인용 ⊂ 검색된 조항 | `rag.py`, `check_sft.py`에 각각 |

### BC-3 상담 대화 (Conversation) — 핵심

**책임**: 자연어 질문 → 도구 선택 → 도구 인자 → 답변 작성 → 금액 검사. 대화 기록 유지. 범위 밖 거절.
**관련 UC**: UC-01(인자 추출), UC-02, UC-04, UC-05

| 모델 요소 | 종류 | 내용 | 현재 코드 |
|---|---|---|---|
| 대화 (Conversation) | **애그리거트 루트** | thread_id, 메시지 목록, 수정 횟수 | LangGraph `State` + `MemorySaver` |
| 메시지 (Message) | 값 객체 | system / user / assistant / tool | dict |
| 도구 호출 (ToolCall) | 값 객체 | 도구 이름 + 인자 | Ollama 응답 dict |
| 단계 기록 (Step) | 값 객체 | 도구, 인자, 결과 (화면·평가용) | `Step` dataclass + state의 dict |
| 도구 목록 (ToolCatalog) | 정책 | LLM에게 보여 주는 도구 스키마 | `TOOLS` (agent.py) — **MCP와 별도로 중복 정의** (I-03) |
| 범위 정책 (ScopePolicy) | 정책 | 안내 범위 5종, 거절 문구 | `SYSTEM` 프롬프트 문자열, `REFUSAL` (make_sft_data.py에 중복) |
| 답변 금액 검사 (AnswerCheck) | 도메인 서비스 | 마지막 계산 합계가 답에 있는가, 최대 1회 재작성 | `check()` (agent_graph.py) |

### BC-4 규정 수집 (Ingestion) — 일반

**책임**: ALIO에서 규정 파일 수집 → HWP 텍스트 추출(표 포함) → 조항 단위 청킹 → 임베딩 색인.
**관련 UC**: UC-07 | **현재 코드**: `scripts/fetch_alio.py`, `hwp.py`, `chunk.py`, `scripts/build_corpus.py`, `retrieve.py`(색인 생성 부분)

### BC-5 모델 실험 (Model Lab) — 지원

**책임**: 평가셋, 학습 데이터 생성·검사, 학습 노트북, 벤치마크, **학습 파이프라인(UC-08, 6주차)**. 제품 실행 경로에 들어가지 않는다.
**현재 코드**: `eval/`, `bench/`, `scripts/make_*_data.py`, `scripts/check_sft.py`, `notebooks/`, (6주차) `src/regulation_agent/lab/pipeline/`

#### 파이프라인 도메인 모델 (6주차 설계)

```
TrainingRun (애그리거트 루트, run.json 하나)
├── run_id: RunId            "ko-toolcall-4b-v2"  (모델 이름 + 버전)
├── fingerprint: Fingerprint 학습 데이터 SHA-256 (train + val)
├── stages: [StageRecord]    단계마다 상태(대기·완료·실패·건너뜀), 시작·끝 시각, 메모
├── artifacts                gguf·어댑터·리포트 경로와 크기
├── metrics: EvalMetrics     평가 결과 (지표별 % + 문항별 성공/실패)
├── gate: GateResult         회귀 검문 결과 (통과 / 실패 이유 목록)
└── published                공개 여부, 비공개/공개, 강제 공개(--force) 여부
```

| 이름 | 종류 | 규칙 (불변식) |
|---|---|---|
| `RunId` | 값 객체 | 소문자·숫자·`-`만, `<모델>-v<번호>` 형식 |
| `Fingerprint` | 값 객체 | 64자리 16진수. 같은 데이터면 항상 같다 |
| `Stage` | 열거형 | 순서 고정: 데이터 검사 → 데이터셋 업로드 → 학습 실행 → 대기 → 내려받기 → 등록 → 평가 → 비교·검문 |
| `TrainingRun` | 애그리거트 | **INV-P1** 앞 단계가 완료(또는 건너뜀)여야 다음 단계 시작. **INV-P2** 완료된 단계는 다시 실행하지 않는다 (재시작 시 건너뜀). **INV-P3** 검문 통과 또는 강제 표시 없이는 공개 불가. **INV-P4** 실패한 단계 뒤로는 진행하지 않는다 |
| `EvalMetrics` | 값 객체 | 지표 6종(도구·인자·금액·규정·거절·전체) 0~100, 문항 ID별 성공 여부 |
| `RegressionGate` | 도메인 서비스 | 이전 공개 모델 대비 지표가 **5%p 넘게** 떨어지면 실패. **범위 밖 거절은 100% 미만이면 실패** (UC-08 10단계) |
| `Comparison` | 도메인 서비스 | 두 `EvalMetrics` → 지표별 전후, 좋아진·나빠진 문항 목록 (리포트 본문) |
| `FailureDiagnosis` | 도메인 서비스 | Kaggle 로그 → 알려진 원인 (메모리 부족, torchao 충돌, 데이터 지문 불일치, 시간 초과 …) |
| `QuotaPolicy` | 도메인 서비스 | 남은 GPU 시간 < 예상 학습 시간 × 1.2 이면 시작 거부 |
| `redact` | 도메인 함수 | 문자열에서 비밀값을 `***`로 바꾼다. 로그·실행 기록·리포트에 쓰기 전에 항상 거친다 |

**포트** (application이 정의, adapter가 구현 — 테스트에서는 가짜로 바꿔 끼운다)

| 포트 | 하는 일 | 실제 구현 |
|---|---|---|
| `TrainingPlatform` | 남은 GPU 시간, 데이터셋 최신 지문, 데이터셋 업로드, 노트북 실행·상태·로그·결과 받기 | Kaggle (`kaggle` 패키지, API 토큰) |
| `ModelRuntime` | 모델 등록, 적용된 템플릿 종류 확인 | Ollama |
| `Evaluator` | 평가셋 실행 → `EvalMetrics` | `bench/agent_eval.py` (별도 프로세스) |
| `ModelRegistry` | 모델 파일 업로드 (비공개/공개) | Hugging Face |
| `RunStore` | `TrainingRun` 읽기·쓰기 | `runs/<실행ID>/run.json` |
| `Waiter` | 다음 확인까지 기다리기 | `time.sleep` (테스트는 즉시 반환) |

## 3. 컨텍스트 맵

```mermaid
flowchart LR
  ING[BC-4 규정 수집] -- "공표 언어: chunks.jsonl" --> KNOW[BC-2 규정 지식]
  CONV[BC-3 상담 대화] -- "고객/공급자 + 부패방지 계층(ACL)" --> TRAV[BC-1 여비 산정]
  CONV -- "고객/공급자" --> KNOW
  LAB[BC-5 모델 실험] -- "순응자: 도구 스키마·프롬프트·계산기 재사용" --> CONV
  MCP{{MCP 서버}} -- "공개 호스트 서비스" --> TRAV
  MCP --> KNOW
  UI{{Streamlit · CLI}} --> CONV
```

| 관계 | 패턴 | 설명 |
|---|---|---|
| 규정 수집 → 규정 지식 | 공표 언어 (Published Language) | `data/processed/chunks.jsonl` 형식이 두 BC 사이 계약 |
| 상담 대화 → 여비 산정 | 고객/공급자 + **ACL** | LLM의 말(`area="시내"`, 거리 생략)을 도메인 값(`same_city=True`, 기본 거리)으로 바꾸는 번역층. 지금은 `agent._run_tool` |
| 상담 대화 → 규정 지식 | 고객/공급자 | `search_regulation(query)` 문자열 계약 |
| 모델 실험 → 상담 대화 | 순응자 (Conformist) | 학습 데이터가 도구 스키마·짧은 프롬프트·계산기 출력 형식을 그대로 따른다. **스키마를 바꾸면 학습 데이터를 다시 만들어야 한다** |
| 외부 앱 → 여비 산정·규정 지식 | 공개 호스트 서비스 (OHS) | MCP 도구. 상담 대화를 거치지 않는다 |
| UI·CLI → 상담 대화 | (어댑터) | BC가 아니라 입력 채널 |

## 4. 보편 언어 (Ubiquitous Language)

문서·시나리오·코드에서 같은 뜻에 같은 말을 쓴다.

| 한국어 | 코드 이름 | 뜻 | 주의 |
|---|---|---|---|
| 직급 | `grade` | 임원 / 1급 / 2급이하 | "3급"은 입력 표현, 도메인 값은 "2급이하" |
| 시내 / 시외 | `area` (도구), `same_city` (계산기) | 같은 시·군 안 여부 | 두 이름이 공존 → ACL에서만 변환 |
| 당일 귀임 | `same_day` | 숙박 없이 그날 복귀 | |
| 왕복 거리 | `round_trip_km` | 근무지 기준 왕복 km | |
| 일수 / 박수 | `days` / `nights` | 2박 3일 → 3 / 2 | |
| 숙박 지역 | `region` | 서울 / 광역시 / 기타 | 도시명이 아니라 상한 구분 |
| 숙박비 미지출 박 | `free_lodging_nights` | 공단 숙소·친지 집 | |
| 운임 | `transport_spent` | 철도·버스·항공 실비 | 특별당일귀임에서는 "교통비"로 표시 |
| 공용차량 | `official_car` | 공용·임차 차량 | |
| 출장 구분 | `trip_type` | 5종 | |
| 여비 명세 / 항목 | `TravelResult` / `Line` | | |
| 합계 | `total` | 항목 합 | 답변 검사의 기준 |
| 조항 / 별표 | `Chunk`, `Hit`, id `규정:제N조` | | |
| 근거 / 인용 | `basis` (계산기), citation (답변) | | 계산기 "basis"와 답변 "근거" 줄은 같은 개념 |
| 가정 | assumptions | 직급·숙박비·거리를 몰라 넣은 값 | 답변에 반드시 밝힘 |
| 거절 문구 | `REFUSAL` | UC-04 고정 문구 | |
| 실행 / 실행 ID | `TrainingRun` / `RunId` | 파이프라인 1회 (모델 1버전) | 같은 ID로 다시 시작하면 이어서 진행 |
| 데이터 지문 | `Fingerprint` | 학습 데이터의 SHA-256 | 노트북·데이터셋 버전 메모·실행 기록에 같은 값 |
| 회귀 검문 | `RegressionGate` | 이전 공개 모델보다 나빠졌는지 판정 | 통과해야 공개 가능 |
| 이전 공개 모델 | `hf/<모델>/release.json` | 비교 기준이 되는 마지막 공개 버전과 그 평가 결과 | |

## 5. 역공학 중 발견한 모델 문제

| ID | 문제 | 관련 BC | 상태 |
|---|---|---|---|
| I-01 | 공용차 숙박출장에 운임 합산 (INV-5 위반) | BC-1 | **해결** |
| I-02 | 임원 식비 인자가 도구 스키마에 없음 | BC-1/BC-3 | **결정 대기** |
| I-03 | 도구 스키마가 에이전트(`TOOLS`)와 MCP(함수 시그니처)에 따로 있음, 기본값도 다름 | BC-3/MCP | **해결 (기본값 공유. 스키마 자체는 LLM용·MCP용이 여전히 따로 — 학습 데이터 고정 때문)** |
| I-05 | 일수·박수 일관성 검사 없음 (INV-4) | BC-1 | **해결** |
| I-06 | 거절 문구가 프롬프트·데이터 생성기에 따로 있음 | BC-3/BC-5 | **해결 (3단계)** |
| I-07 | 인용 파싱은 `rag.parse_citations` 하나지만, "인용이 검색된 조항 안에 있는가" 검증 로직은 `rag.py`와 `check_sft.py`에 각각 구현 | BC-2/BC-5 | **해결 (`knowledge/domain/model.py`의 `invalid_citations`, `article_ids_in_text`)** |
| I-08 | 여비 기준표에 규정 개정일이 없음 → 개정 후 어느 기준인지 모름 | BC-1 | **해결 (`REVISED`, `TravelResult.revised`)** |
