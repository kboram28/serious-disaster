# 시스템 설계: 산업재해 RAG 챗봇 V3

어떤 부품이 어떤 일을 맡고, 부품끼리 어떻게 연결되는지 정리한다.
무엇을 만드는지는 [PRD](PRD.md), 일이 일어나는 순서는 [프로세스 플로우](process_flow.md), 기술 선택의 이유는 [결정 기록](../decisions.md)을 따른다.

## 1. 전체 구성도

![전체 구성도](architecture.drawio.svg)

> 그림 파일 [architecture.drawio.svg](architecture.drawio.svg)는 그림이면서 draw.io 편집 정보를 함께 담고 있다. 고칠 때는 이 파일을 draw.io(또는 VS Code의 Draw.io Integration 확장)로 열어 고치고 저장하면 이 문서의 그림도 함께 바뀐다. 실선은 1순위, 점선은 2순위 또는 아직 정하지 않은 부분이다.

### 부품별 역할

| 부품 | 맡은 일 | 결정 |
|---|---|---|
| 사용자 브라우저 (React + TypeScript) | 챗봇 화면, 사례 검색, 통계, 대화 목록. 게스트 ID를 브라우저에 보관. 답변을 스트리밍으로 받아 글자 단위로 표시 | [21], [20] |
| Caddy | 외부에서 들어오는 유일한 입구. HTTPS 인증서를 자동으로 발급·갱신하고, React 빌드 파일을 내려 주고, `/api` 요청만 백엔드로 넘김 | [22] |
| FastAPI 백엔드 | 모든 기능의 처리. 요청 확인(게스트 ID, 횟수 제한, 형식) → 질문 이해 → 검색 → 답변 → 인용 확인 → 저장 | [14], [23] |
| PostgreSQL + pgvector | 사례·지침·조문 조각과 벡터, 대화·답변·피드백을 한 DB에 저장. 조건 거르기와 벡터 검색을 SQL 한 번에 처리 | [17] |
| 지침 원본 PDF | 지침 그림을 요청이 올 때 쪽 이미지에서 잘라 보여 주기 위해 서버 디스크에 둠 | [26] |
| 정리 작업 | 하루 한 번 90일 지난 대화를 지우고 DB를 백업. 실행 방식은 5장에서 정함 | PRD 7장 |
| Redis + arq 작업자 (2순위) | 업로드·사진 분석처럼 오래 걸리는 일을 요청과 분리해 처리 | [19] |
| OpenAI API | 질문 이해, 답변 생성, 임베딩, 재해 분류. 백엔드와 데이터 준비 단계만 부름 (화면은 부르지 않음) | [10] |
| 데이터 준비 | 수집·가공한 조각과 벡터를 DB에 적재. 서비스 요청과 분리되어 있음. 기본은 개발 PC에서 실행하고(사람의 원문 대조도 여기서 함), 집 IP가 바뀌거나 PC를 쓸 수 없으면 서버에서도 같은 코드로 실행. 법령 API는 등록한 IP에서만 호출되므로 개발 PC와 서버의 탄력적 IP를 둘 다 등록 | [22], [25]~[28] |
| GitHub Actions | 커밋마다 테스트, ruff, 커버리지 확인. 서버 배포 방식은 아직 정하지 않음 | CLAUDE.md 3장 |

## 2. 백엔드 내부 구조

### 2.1 층과 규칙

```mermaid
flowchart TD
    client(["화면 (React)"]) --> api

    subgraph api["api/v1: 요청 받기와 응답 형식"]
        a1["chat · conversations · feedback"]
        a2["classify · cases · stats"]
        a3["guides · laws · incident"]
        deps["공통 확인 (deps): 게스트 ID, 요청 횟수 제한"]
    end

    subgraph services["services: 흐름 조립"]
        s1["chat_service (1번 흐름)"]
        s2["incident_service (2번)"]
        s3["case · stats · classify · conversation · feedback · source_service"]
    end

    subgraph rag["rag: 질문 이해 · 검색 · 답변 · 인용 확인 · 분류"]
        r1["understand · filters · search(vector, bm25, rrf)"]
        r2["answer · citations · classify · prompts"]
        llm["llm: OpenAI 호출 (시간 제한, 다시 시도)"]
    end

    subgraph repos["repositories: DB 읽기·쓰기만"]
        p1["conversation · message · feedback"]
        p2["case · chunk (지침·조문, 벡터 검색 SQL)"]
    end

    db[("PostgreSQL + pgvector")]
    openai["OpenAI API"]

    api --> services
    services --> rag
    services --> repos
    rag -- "검색할 때 읽기만" --> repos
    repos --> db
    llm --> openai
```

| 층 | 하는 일 | 부를 수 있는 층 | 하지 않는 일 |
|---|---|---|---|
| `api/v1` | 요청을 받아 형식을 확인하고(Pydantic 스키마), 서비스를 부르고, 응답·SSE로 돌려줌. 게스트 ID와 요청 횟수 제한은 공통 확인(`deps`)에서 처리 | services | DB나 OpenAI를 직접 부르지 않음 (CLAUDE.md 2장) |
| `services` | 프로세스 플로우의 한 흐름을 처음부터 끝까지 조립. 저장 순서와 실패 처리를 책임짐 | rag, repositories | SQL을 직접 쓰지 않음 |
| `rag` | 질문 이해, 검색, 답변 생성, 인용 확인, 분류. LLM 호출은 `llm` 한 곳에서만 | repositories (검색할 때 읽기만) | 대화 저장 같은 쓰기를 하지 않음, api·services를 부르지 않음 |
| `repositories` | 테이블 하나 또는 비슷한 테이블 묶음의 읽기·쓰기 | (없음) | 다른 층을 부르지 않음 |
| `db` | 테이블 정의, DB 연결(세션) | (없음) | |
| `schemas` | 요청·응답 모양 정의. 이것이 곧 API 명세 | (없음) | |

**왜 이렇게 나누나**: 층마다 바뀌는 이유가 다르기 때문이다. 화면이 원하는 응답 모양이 바뀌면 `api`·`schemas`만, 검색 방식이 바뀌면 `rag`만, 테이블이 바뀌면 `repositories`·`db`만 고친다. 테스트도 층별로 나눌 수 있다. 예를 들어 `rag`는 가짜 LLM 응답으로, `services`는 가짜 저장소로 시험한다.

### 2.2 폴더와 모듈

```
backend/app/
  main.py        앱 만들기, 라우터 등록, 오류 처리기 연결
  config.py      설정 (.env와 환경변수에서 읽기, 값을 출력하지 않음)
  errors.py      공통 오류 형식
  api/v1/
    deps.py          게스트 ID 확인·발급, 요청 횟수 제한
    chat.py          질문 → SSE 답변 (1·2번 흐름)
    conversations.py 대화 목록·열기·지우기 (5.1)
    feedback.py      피드백 (5.2)
    classify.py      재해 분류 (4번)
    cases.py         사례 목록·상세 (3번)
    stats.py         통계 (6번)
    guides.py        지침 원문·그림 (FR-08)
    laws.py          조문 원문 (FR-08)
    incident.py      "사고가 났어요" 버튼 → 고정 절차 (FR-07 5번)
  schemas/       위 엔드포인트마다 요청·응답 모양
  services/
    chat_service.py         1번 흐름 조립 (의도에 따라 incident·stats로 넘김)
    incident_service.py     119 고지 + 고정 절차 + 비슷한 사례
    stats_service.py        공통 집계 (통계 화면, 사례 건수, 챗봇 통계 질문이 함께 씀)
    case_service.py · classify_service.py · conversation_service.py · feedback_service.py
    source_service.py       지침·조문 원문 조회, 폐지 지침 안내, 그림 자르기
    cleanup.py              90일 지난 대화 삭제 (정리 작업이 부름)
  rag/
    llm.py         OpenAI 호출 한 곳 (시간 제한 15초/60초, 다시 시도 2번)
    understand.py  질문 이해: 의도·조건·검색 문장
    filters.py     조건 거르기 (질문에 적힌 조건과 추측한 조건 구분, 결정 [18])
    search/        vector.py · bm25.py · rrf.py (방식은 실험으로 결정)
    answer.py      답변 생성 (스트리밍)
    citations.py   인용 확인
    classify.py    재해 분류 ("사고 설명 아님", "정보 부족" 포함)
    prompts/       프롬프트 파일 (사람이 꼭 읽는 코드)
  repositories/
    conversation_repo.py · message_repo.py · feedback_repo.py
    case_repo.py   사례 조회, 조건별 건수
    chunk_repo.py  지침·조문 조각 조회, 조건 + 벡터 검색 SQL
  db/
    models.py      테이블 정의 (ERD에서 정함)
    session.py     DB 연결
  content/
    incident_procedure.md   사람이 검토한 사고 대응 절차 문서 (결정 [29])
backend/tests/   층별 테스트 (OpenAI는 가짜 응답)
backend/alembic/ DB 구조 변경 이력 (마이그레이션)
```

### 2.3 프로세스 플로우 단계와 모듈

| 흐름의 단계 | 맡는 모듈 |
|---|---|
| 게스트 ID 확인·발급, 요청 횟수 제한 | `api/v1/deps.py` |
| 질문 형식 확인 | `schemas/` (Pydantic) |
| 이전 대화 조건 불러오기 | `conversation_service` → `message_repo` |
| 질문 이해 (의도·조건·검색 문장) | `rag/understand.py` → `rag/llm.py` |
| 의도에 따라 나누기 | `chat_service` |
| 사고 대응: 119 고지, 고정 절차 | `incident_service` + `content/incident_procedure.md` |
| 통계 집계 | `stats_service` → `case_repo` |
| 검색 (폐지 지침 제외) | `rag/filters.py`, `rag/search/` → `chunk_repo`, `case_repo` |
| 답변 생성, SSE 전송 | `rag/answer.py` → `api/v1/chat.py` |
| 인용 확인 | `rag/citations.py` |
| 대화·답변 저장, "근거 없음" 기록 | `chat_service` → `message_repo` |
| 재해 분류 | `classify_service` → `rag/classify.py` |
| 사례 목록·상세 | `case_service` → `case_repo` |
| 지침 그림 자르기, 조문 원문, 폐지 안내 | `source_service` → `chunk_repo` |
| 대화 지우기, 피드백 | `conversation_service`, `feedback_service` |
| 90일 정리 | `services/cleanup.py` (실행 방식은 5장) |

### 2.4 V2.2 코드에서 옮겨 올 것

`v2/`는 비교 기준이라 고치지 않는다(CLAUDE.md 4장). 아래 함수를 새 위치로 **복사해서** 고친다.

| V2.2 (`v2/rag.py`) | V3 위치 | 바뀌는 점 |
|---|---|---|
| `parse_query` | `rag/understand.py` | 의도에 "사고 대응", "무관" 추가, 지침·조문 검색 문장 |
| `filter_mask` | `rag/filters.py` | pandas 대신 SQL 조건으로, 명시 조건과 추측 조건 구분 (결정 [18]) |
| `search` | `rag/search/vector.py` + `chunk_repo` | numpy 대신 pgvector, 사례 + 지침 + 조문 (결정 [17]) |
| `stats_block` | `services/stats_service.py` | 통계 화면과 챗봇이 함께 쓰는 공통 집계로 |
| `check_citations` | `rag/citations.py` | 사례 번호 + 지침·조문 번호 (결정 [12]) |
| `classify` | `rag/classify.py` | "사고 설명 아님", "정보 부족" 추가 (FR-06) |
| `chat_json`, `client` | `rag/llm.py` | 시간 제한, 다시 시도, 비동기 |
| `describe_image` | `rag/vision.py` (2순위) | 사진 분석 (FR-12) |

## 3. 대표 요청의 처리 순서

### 3.1 챗봇 질문 하나 (1번 흐름, 사례·예방·법령 의도)

```mermaid
sequenceDiagram
    autonumber
    participant B as 브라우저
    participant C as Caddy
    participant A as api/v1/chat + deps
    participant S as chat_service
    participant G as rag
    participant P as repositories
    participant D as PostgreSQL
    participant O as OpenAI

    B->>C: POST /api/v1/chat (질문, 게스트 ID, 대화 번호)
    C->>A: 그대로 전달
    A->>A: 게스트 ID 확인, 요청 횟수 제한, 형식 확인
    alt 제한을 넘거나 형식이 틀림
        A-->>B: 429 또는 400 (LLM을 부르지 않음)
    end
    A->>S: 질문 처리 시작
    S->>P: 이전 대화의 조건 읽기
    P->>D: SELECT
    S->>G: 질문 이해
    G->>O: 의도, 조건, 검색 문장 요청
    O-->>G: 결과
    S->>G: 검색 (폐지 지침 제외)
    G->>P: 조건 + 벡터 검색
    P->>D: SQL 한 번 (pgvector)
    D-->>G: 사례, 지침, 조문 조각
    alt 근거 없음
        S-->>A: 정해진 문장 (LLM 부르지 않음)
        A-->>B: SSE token, done
        S->>P: 저장 (근거 없음 표시)
    else 근거 있음
        S->>G: 답변 생성 (스트리밍)
        G->>O: 근거와 함께 요청
        loop 조각이 올 때마다
            O-->>G: 답변 조각
            G-->>A: 조각 전달
            A-->>B: SSE token
        end
        S->>G: 인용 확인
        S->>P: 대화와 답변 저장
        P->>D: INSERT
        A-->>B: SSE citations (출처 목록, 확인 결과)
        A-->>B: SSE done (답변 번호)
    end
    Note over A,O: OpenAI 실패나 첫 조각 15초 초과면 SSE error를 보내고, 완료된 답변으로 저장하지 않는다
```

| 번호 | 설명 |
|---|---|
| 3 | 싼 확인(게스트 ID, 횟수, 형식)을 비싼 LLM 호출보다 먼저 한다 |
| 8~10 | 질문 이해는 OpenAI를 한 번 부른다. 실패하면 `rag/llm.py`가 2번까지 다시 시도한다 |
| 11~14 | 조건 거르기와 벡터 검색을 SQL 한 번으로 처리한다 (결정 [17]) |
| 근거 없음 | 답변용 LLM을 부르지 않고 정해진 문장을 보낸다. 관리자 통계를 위해 "근거 없음"을 표시해 저장한다 |
| 조각 반복 | OpenAI가 보내는 조각을 받는 대로 브라우저로 넘긴다. 첫 글자가 3초 안에 나오게 하는 핵심 (결정 [23]) |
| 인용 확인 → 저장 | 답변이 끝나야 인용 번호를 다 알 수 있어서 마지막에 확인하고, 확인까지 끝난 답변을 저장한다 |
| citations, done | 출처 목록과 확인 결과를 보내고, 마지막에 답변 번호를 보낸다. 화면은 이 번호로 피드백을 남긴다 |

SSE 이벤트 이름(`notice`, `token`, `citations`, `done`, `error`)과 내용은 API 명세서에서 확정한다.

### 3.2 "사고가 났어요" 버튼 (2번 흐름, LLM 없음)

```mermaid
sequenceDiagram
    participant B as 브라우저
    participant A as api/v1/incident
    participant I as incident_service
    participant F as content/incident_procedure.md

    B->>A: GET /api/v1/incident
    A->>I: 고정 절차 요청
    I->>F: 검토된 절차 문서 읽기
    F-->>I: 단계와 근거 조문 번호
    I-->>A: 119 고지 + 절차
    A-->>B: 119 고지 + 절차 + 근거 조문
    Note over B,F: OpenAI와 DB를 거치지 않으므로 둘이 멈춰도 동작하고, 요청 횟수 제한에 세지 않는다
```

질문으로 들어온 사고 대응(의도 = 사고 대응)은 3.1의 질문 이해 뒤에 이 순서를 먼저 실행해 SSE `notice`로 119 고지와 절차를 보내고, 이어서 비슷한 사례를 3.1과 같은 방식으로 찾는다.

## 4. 공통 처리

### 4.1 오류 응답 형식

모든 오류는 같은 모양으로 돌려준다. `errors.py`의 오류 처리기가 만든다.

```json
{"error": {"code": "RATE_LIMITED", "message": "잠시 후 다시 시도해 주세요.", "request_id": "b1f3..."}}
```

| HTTP | code | 언제 | 근거 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 형식이 틀린 입력, 목록 밖 조건 값, 형식이 틀린 게스트 ID. FastAPI 기본값인 422 대신 400으로 바꿔 돌려줌 | PRD 6.2 완료 조건 |
| 401 | `UNAUTHORIZED` | 로그인 필요 (2순위) | FR-01, FR-14 |
| 403 | `FORBIDDEN` | 권한 없음 (2순위, 관리자 화면) | FR-14 |
| 404 | `NOT_FOUND` | 없는 것, 또는 남의 것 (있는지조차 알려 주지 않음) | FR-02 4번, FR-08·09·13 |
| 413 | `PAYLOAD_TOO_LARGE` | 업로드 크기 초과 (2순위) | FR-11, FR-12 |
| 429 | `RATE_LIMITED` | 요청 횟수 제한 초과. `Retry-After` 헤더로 다시 시도할 수 있는 시각을 알림 | PRD 7장 |
| 503 | `UPSTREAM_UNAVAILABLE` | OpenAI가 다시 시도 후에도 실패 (스트리밍이 아닌 요청, 예: 재해 분류) | PRD 7장 신뢰성 |
| 500 | `INTERNAL_ERROR` | 예상하지 못한 오류. 내부 내용(파일 경로, SQL 등)은 보여 주지 않고 `request_id`만 줌 | |

스트리밍 중에 생긴 오류는 HTTP 상태를 바꿀 수 없으므로 SSE `error` 이벤트에 같은 `code`, `message`를 담아 보낸다.

### 4.2 게스트 ID

- **만드는 법**: 처음 온 요청에 서버가 무작위 UUID(버전 4)를 만든다. 짐작할 수 없는 값이어야 남의 대화를 열 수 없다
- **보내는 법**: 서버가 쿠키로 심고, 브라우저가 요청마다 자동으로 붙인다
  - `HttpOnly`: 화면의 자바스크립트가 읽을 수 없음 → 악성 스크립트(XSS)가 빼 가기 어려움
  - `Secure`: HTTPS에서만 보냄
  - `SameSite=Lax`: 다른 사이트에서 몰래 보내는 쓰기 요청(CSRF)에 쿠키가 붙지 않음
  - 유효 기간 90일, 요청마다 다시 90일로 연장 (대화 보관 기간과 맞춤, PRD 7장)
- **확인**: 형식이 UUID가 아니면 400. 대화·답변·피드백을 열거나 바꿀 때는 항상 주인이 이 게스트 ID인지 확인하고, 아니면 404
- **화면과 같은 주소**: Caddy가 화면과 `/api`를 같은 도메인으로 내보내므로 쿠키가 그대로 붙고 CORS 설정이 필요 없다. 로컬 개발은 Vite의 프록시로 같은 효과를 낸다
- 2순위 JWT 로그인의 refresh 토큰도 같은 방식(HttpOnly 쿠키)으로 보관한다 (결정 [20])

### 4.3 요청 횟수 제한

- **어디에 세나**: 백엔드 서버의 메모리. 서버가 한 대이고, IP를 DB에 남기지 않는다는 원칙(PRD 7장)과 맞는다
- **무엇을 세나**: 게스트 ID별(분당 5회, 하루 20회), IP별(하루), 서비스 전체(하루 60회). 하루는 한국 시간 자정에 초기화
- **어떤 요청에 거나**: LLM을 부르는 요청만 (챗봇 질문, 재해 분류, 2순위 업로드·사진). 사례 검색, 통계, 대화 목록, 피드백, "사고가 났어요" 버튼은 세지 않음
- **넘으면**: 429와 `Retry-After`. LLM을 부르기 전에 막는다
- **값은 설정으로**: 숫자는 코드가 아니라 환경변수로 둬서 시연 날에만 올릴 수 있게 함
- **한계**: 서버를 다시 켜면 숫자가 0이 된다(마지막 안전장치는 OpenAI 사용 한도). 백엔드를 여러 프로세스로 띄우면 프로세스마다 따로 세므로, 백엔드는 프로세스 하나(비동기로 동시 요청 처리)로 띄운다. Redis가 들어오면(2순위) Redis로 옮긴다

### 4.4 설정과 키

- `config.py`가 `.env`(로컬)와 환경변수(서버)에서 읽는다. 키 값은 코드, 로그, 응답, 문서에 출력하지 않는다 (CLAUDE.md 4장)
- 백엔드가 쓰는 설정: OpenAI 키, DB 주소, 요청 횟수 제한 값, OpenAI 시간 제한, 쿠키 설정
- 법령 API·공공데이터포털 키는 데이터 준비 단계에서만 쓴다. 서비스용 `backend` 컨테이너에는 넣지 않고, 서버에서 수집을 돌릴 때만 그 실행에 환경변수로 넣는다

### 4.5 로그

| 남기는 것 | 남기지 않는 것 |
|---|---|
| 요청 번호(`request_id`), 방법·경로, 응답 상태, 걸린 시간 | 질문·답변 원문 (DB에만 저장, PRD 7장) |
| OpenAI 호출마다 걸린 시간, 토큰 수 (비용 추적) | IP 주소 (PRD 7장) |
| 인용 확인에서 걸러진 번호 수, "근거 없음" 여부 | 게스트 ID 전체 값, API 키 |
| 오류의 종류와 위치 | 사용자가 적은 피드백 이유 원문 |

`request_id`는 오류 응답에도 넣는다. 사용자가 이 번호를 알려 주면 로그에서 그 요청을 찾을 수 있다.

### 4.6 OpenAI 호출

- `rag/llm.py` 한 곳에서만 부른다
- 시간 제한: 첫 조각 15초, 전체 60초 (PRD 7장)
- 다시 시도: 시간 초과, 429, 5xx일 때 간격을 늘려 가며(지수 백오프) 2번까지
- **스트리밍은 첫 조각을 보낸 뒤에는 다시 시도하지 않는다.** 이미 화면에 나간 글자를 되돌릴 수 없어서, 그 뒤의 실패는 SSE `error`로 알린다

### 4.7 DB 연결과 트랜잭션

- 요청마다 DB 세션을 하나 열고, 요청이 끝나면 닫는다 (FastAPI 의존성)
- 저장의 시작과 끝(커밋)은 `services`가 정한다. 예: 대화 지우기는 대화·답변·피드백 삭제를 한 트랜잭션으로 묶어, 일부만 지워지는 일이 없게 한다
- 스트리밍 답변은 끝까지 받고 인용 확인까지 마친 뒤에 한 번에 저장한다 (중단되면 저장하지 않음)

### 4.8 정리 작업

- Docker Compose 안의 **작업 컨테이너**로 실행한다. 백엔드와 같은 이미지를 쓰고, 하루 한 번(한국 시간 새벽 3시) 실행한다
- 하는 일: 마지막 사용 후 90일 지난 대화 삭제(`services/cleanup.py`), DB 백업(`pg_dump`)
- 로그에는 지운 건수와 백업 성공 여부만 남긴다. 백업 파일을 둘 곳은 배포 때 정한다 (PRD 10장)
- Compose 파일에 들어 있어서 새 서버에서도 같은 명령으로 재현된다 (결정 [22])

## 5. 배포 구성

### 5.1 Docker Compose 컨테이너

```mermaid
flowchart LR
    internet(["인터넷"]) -- "80, 443만 열림" --> caddy

    subgraph compose["docker compose (EC2 한 대)"]
        caddy["caddy<br>HTTPS, 화면 파일, /api 전달"]
        backend["backend<br>FastAPI, 프로세스 1개"]
        db[("db<br>PostgreSQL + pgvector")]
        jobs["jobs<br>하루 1번: 90일 삭제, 백업"]
        redis["redis (2순위)"]
        worker["worker (2순위)"]
    end

    caddy --> backend
    backend --> db
    jobs --> db
    backend -.-> redis -.-> worker -.-> db

    v1[("db 데이터")] --- db
    v2[("인증서")] --- caddy
    v3[("지침 PDF, 읽기 전용")] --- backend
    v4[("백업 파일")] --- jobs
```

| 컨테이너 | 이미지 | 하는 일 | 밖으로 열린 포트 |
|---|---|---|---|
| `caddy` | Caddy + 화면 빌드 파일 (화면을 빌드해 이미지 안에 넣음) | HTTPS 인증서 자동 발급·갱신, 화면 파일 제공, `/api`를 backend로 전달 | 80, 443 |
| `backend` | 백엔드 이미지 | FastAPI. 요청 횟수를 메모리에서 세므로 프로세스 1개로 실행 (4.3). 시작 전에 DB 구조 변경(Alembic)을 적용 | 없음 |
| `db` | PostgreSQL + pgvector 공식 이미지 | 모든 데이터 저장 | 없음 (밖에서 접속 불가) |
| `jobs` | 백엔드와 같은 이미지 | 하루 한 번 90일 지난 대화 삭제와 DB 백업 (4.8) | 없음 |
| `redis`, `worker` | (2순위) | 업로드·사진 분석 작업 (결정 [19]) | 없음 |

| 저장 공간 (볼륨) | 붙는 곳 | 이유 |
|---|---|---|
| db 데이터 | db | 컨테이너를 다시 만들어도 데이터가 남게 |
| 인증서 | caddy | 다시 시작할 때마다 인증서를 새로 받지 않게 (발급 횟수 제한) |
| 지침 PDF (읽기 전용) | backend | 그림 자르기용 원본 (결정 [26]). 이미지에 넣으면 이미지가 약 460MB 커지므로 따로 붙임 |
| 백업 파일 | jobs | 백업을 서버 디스크에 두는 경우. S3로 옮길지는 배포 때 정함 |

`backend`와 `db`는 밖에서 바로 접속할 수 없고, 모든 요청은 `caddy`를 거친다.

### 5.2 세 가지 환경

| | 로컬 개발 | CI (GitHub Actions) | 서버 (EC2) |
|---|---|---|---|
| 목적 | 만들면서 바로 확인 | 커밋마다 자동 검사 | 실제 서비스 |
| 실행 | `db`만 Compose로 띄우고, 백엔드는 자동 재시작 모드, 화면은 Vite 개발 서버(프록시로 `/api` 연결) | ruff 검사, 테스트(PostgreSQL + pgvector 컨테이너 사용), 커버리지 75% 확인, 화면 빌드 확인 | 전체 Compose |
| OpenAI | 실제 키 (`.env`) | 부르지 않음 (가짜 응답, 키 없이 통과해야 함) | 실제 키 (서버 환경변수) |
| 데이터 | 개발 PC에서 만든 조각을 적재 | 테스트용 작은 데이터 | 개발 PC에서 만든 조각을 적재 |

같은 Compose 파일과 이미지를 세 곳에서 함께 쓴다 (결정 [22]: "새 서버에서 명령 몇 개로 재현").

### 5.3 서버 보안 설정

- 열린 포트: 80, 443 (모두에게), 22 SSH (내 IP만)
- 탄력적 IP를 붙여 주소를 고정하고, 이 IP를 법령 API에도 등록한다 (결정 [22]). 평소 수집은 개발 PC에서 하지만, 집 IP가 바뀌거나 PC를 쓸 수 없을 때 서버에서 수집할 수 있게 하기 위함
- 서버의 키는 서버 환경변수 파일에만 두고 저장소에 올리지 않는다

### 5.4 아직 정하지 않은 것

| 질문 | 제안 | 언제 |
|---|---|---|
| 서버에 배포하는 방법 | 1순위는 직접 배포(SSH 접속 → 코드 받기 → Compose 다시 빌드)를 스크립트 하나로 만들고, 여유가 생기면 GitHub Actions 자동 배포로 바꿈 | 배포 때 |
| 개발 PC에서 만든 조각·벡터를 서버 DB에 넣는 방법 | 개발 PC에서 DB를 덤프 파일로 내보내 서버에서 복원 (임베딩을 서버에서 다시 만들지 않아 비용이 들지 않음) | 배포 때 |
| 서버 사양, 백업 위치 | 월 5만 원 안에서 (PRD 7장) | 배포 때 |

## 6. 2순위가 들어올 자리

2순위 기능(PRD 5.1)은 1순위가 끝난 뒤에 만든다. 그때 1순위를 뜯어고치지 않도록, 들어올 자리를 미리 정해 둔다. 흐름은 [프로세스 플로우](process_flow.md) 7~10번에 있다.

| 2순위 기능 | 새로 생기는 것 | 1순위에서 미리 지킬 것 |
|---|---|---|
| 회원가입·로그인 (FR-01) | `api/v1/auth.py`, `services/auth_service.py`, 계정·refresh 토큰 테이블 | 대화의 주인이 게스트 ID일 수도, 계정일 수도 있게 DB를 설계 (ERD). 게스트 ID와 refresh 토큰을 같은 방식(HttpOnly 쿠키)으로 다룸 (4.2) |
| 파일 업로드 분석 (FR-11) | `api/v1/uploads.py`, `worker/`(arq 작업자), Compose의 `redis`·`worker`, 분석 작업 테이블 | 재해 분류를 `rag/classify.py`에 두어 화면 요청과 작업자가 함께 씀. 오류 형식에 413을 미리 넣어 둠 (4.1) |
| 사진 분석 (FR-12) | `rag/vision.py`, 업로드와 같은 작업 구조 | 검색과 인용 확인을 `rag/search/`, `rag/citations.py`에 두어 챗봇과 함께 씀 |
| 관리자 통계 (FR-14) | `api/v1/admin.py`, `services/admin_service.py` | 계정에 운영자 권한 표시 자리. 답변마다 "근거 없음" 여부를 저장 (3.1), 피드백 이유를 저장 (프로세스 플로우 5.2) |
| AWS 배포 | 배포 스크립트 또는 GitHub Actions 배포 | 로컬·CI·서버가 같은 Compose 파일을 씀 (5.2) |
| 요청 횟수 제한 이동 | Redis에 세기 | 제한 코드를 `api/v1/deps.py` 한 곳에 두어, 세는 장소만 메모리 → Redis로 바꾸면 되게 함 (4.3) |

**원칙**: 2순위 코드는 미리 만들지 않는다. 다만 1순위 코드가 2순위를 막지 않도록 위의 "미리 지킬 것"만 지킨다. 쓰이지 않는 부품을 미리 넣으면 Compose·테스트·배포만 복잡해지기 때문이다 (결정 [19]의 이유와 같음).
