# 시스템 설계: 산업재해 RAG 챗봇 V3

어떤 부품이 어떤 일을 맡고, 부품끼리 어떻게 연결되는지 정리한다.
무엇을 만드는지는 [PRD](PRD.md), 일이 일어나는 순서는 [프로세스 플로우](process_flow.md), 기술 선택의 이유는 [결정 기록](../decisions.md)을 따른다.

## 1. 전체 구성도

![전체 구성도](architecture.drawio.svg)

> 그림 파일 [architecture.drawio.svg](architecture.drawio.svg)는 그림이면서 draw.io 편집 정보를 함께 담고 있다. 고칠 때는 이 파일을 draw.io(또는 VS Code의 Draw.io Integration 확장)로 열어 고치고 저장하면 이 문서의 그림도 함께 바뀐다. 실선은 1순위, 점선은 2순위 또는 아직 정하지 않은 부분이다.

### 부품별 역할

| 부품 | 맡은 일 | 결정 |
|---|---|---|
| 사용자 브라우저 (React + TypeScript) | 챗봇 화면, 사례 검색, 통계, 대화 목록(회원). 게스트 ID·로그인 토큰 쿠키를 보관. 게스트의 앞 대화는 화면이 들고 있다가 질문과 함께 보냄. 답변을 스트리밍으로 받아 글자 단위로 표시 | [21], [20], [34] |
| Caddy | 외부에서 들어오는 유일한 입구. HTTPS 인증서를 자동으로 발급·갱신하고, React 빌드 파일을 내려 주고, `/api` 요청만 백엔드로 넘김 | [22] |
| FastAPI 백엔드 | 모든 기능의 처리. 요청 확인(로그인·게스트 ID, 이용 한도, 형식) → 질문 이해 → 검색 → 답변 → 인용 확인 → 저장(회원만) | [14], [23], [34] |
| PostgreSQL + pgvector | 사례·지침·조문 조각과 벡터, 계정·로그인 토큰, 회원의 대화·답변·피드백, 게스트·방문 기록·일별 방문 통계를 한 DB에 저장. 조건 거르기와 벡터 검색을 SQL 한 번에 처리 | [17], [33] |
| 지침 원본 PDF | 지침 그림을 요청이 올 때 쪽 이미지에서 잘라 보여 주기 위해 서버 디스크에 둠 | [26] |
| 정리 작업 | 하루 한 번 전날 방문 숫자를 합계로 남기고, 90일 지난 회원 대화·방문 기록·게스트를 지우고, DB를 백업. 실행 방식은 4.8 | PRD 7장, [33] |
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
        a4["auth · me"]
        deps["공통 확인 (deps): 로그인·게스트 ID, 이용 한도"]
    end

    subgraph services["services: 흐름 조립"]
        s1["chat_service (1번 흐름)"]
        s2["incident_service (2번)"]
        s3["case · stats · classify · conversation · feedback · source_service"]
        s4["auth · usage · visit_service"]
    end

    subgraph rag["rag: 질문 이해 · 검색 · 답변 · 인용 확인 · 분류"]
        r1["understand · filters · search(vector, bm25, rrf)"]
        r2["answer · citations · classify · prompts"]
        llm["llm: OpenAI 호출 (시간 제한, 다시 시도)"]
    end

    subgraph repos["repositories: DB 읽기·쓰기만"]
        p1["conversation · message · feedback"]
        p2["case · chunk (지침·조문, 벡터 검색 SQL)"]
        p3["account · token · guest · visit_stats"]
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
| `api/v1` | 요청을 받아 형식을 확인하고(Pydantic 스키마), 서비스를 부르고, 응답·SSE로 돌려줌. 로그인·게스트 ID 확인과 이용 한도는 공통 확인(`deps`)에서 처리 | services | DB나 OpenAI를 직접 부르지 않음 (CLAUDE.md 2장) |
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
    deps.py          현재 사용자 확인(로그인 토큰 → 회원·등급 / 없으면 게스트 ID 확인·발급), 이용 한도
    auth.py          회원가입·로그인·연장·로그아웃·탈퇴 (7번 흐름)
    me.py            현재 사용자: 등급, 오늘 남은 질문 수. 화면이 처음 열릴 때 부르며 방문을 기록 (5.0)
    chat.py          질문 → SSE 답변 (1·2번 흐름)
    conversations.py 대화 목록·열기·지우기, 회원만 (5.1)
    feedback.py      피드백, 회원만 (5.2)
    classify.py      재해 분류 (4번)
    cases.py         사례 목록·상세 (3번)
    stats.py         통계 (6번)
    guides.py        지침 원문·그림 (FR-08)
    laws.py          조문 원문 (FR-08)
    incident.py      "사고가 났어요" 버튼 → 고정 절차 (FR-07 5번)
  schemas/       위 엔드포인트마다 요청·응답 모양
  services/
    chat_service.py         1번 흐름 조립 (의도에 따라 incident·stats로 넘김). 회원이면 저장, 게스트면 날짜별 숫자만
    incident_service.py     119 고지 + 고정 절차 + 비슷한 사례
    stats_service.py        공통 집계 (통계 화면, 사례 건수, 챗봇 통계 질문이 함께 씀)
    case_service.py · classify_service.py · conversation_service.py · feedback_service.py
    source_service.py       지침·조문 원문 조회, 폐지 지침 안내, 그림 자르기
    auth_service.py         가입(bcrypt), 로그인, 토큰 발급·연장·폐기, 탈퇴(한 트랜잭션 삭제)
    usage_service.py        등급별 이용 한도 세기 (4.3)
    visit_service.py        방문 기록 (하루 한 줄)
    cleanup.py              밤 집계(일별 방문 통계) 후 90일 지난 회원 대화·방문 기록·게스트, 만료된 refresh 토큰 삭제 (정리 작업이 부름)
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
    account_repo.py · token_repo.py   계정, refresh 토큰 기록
    guest_repo.py  게스트, 방문 기록 (브라우저·날짜마다 한 줄, 로그인했으면 계정 ID)
    visit_stats_repo.py   일별 방문 통계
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
| 현재 사용자 확인 (로그인 토큰 / 게스트 ID 확인·발급) | `api/v1/deps.py` |
| 이용 한도 (등급별) | `api/v1/deps.py` → `usage_service` |
| 회원가입·로그인·연장·로그아웃 | `api/v1/auth.py` → `auth_service` → `account_repo`, `token_repo` |
| 탈퇴 | `api/v1/auth.py` → `auth_service` → `account_repo`, `conversation_repo`, `token_repo`, `guest_repo` (한 트랜잭션) |
| 방문 기록 | `api/v1/me.py` → `visit_service` → `guest_repo` |
| 질문 형식 확인 | `schemas/` (Pydantic) |
| 앞 대화 조건 가져오기 | 회원: `conversation_service` → `message_repo` / 게스트: 요청에 담긴 앞 대화 (`schemas/`) |
| 질문 이해 (의도·조건·검색 문장) | `rag/understand.py` → `rag/llm.py` |
| 의도에 따라 나누기 | `chat_service` |
| 사고 대응: 119 고지, 고정 절차 | `incident_service` + `content/incident_procedure.md` |
| 통계 집계 | `stats_service` → `case_repo` |
| 검색 (폐지 지침 제외) | `rag/filters.py`, `rag/search/` → `chunk_repo`, `case_repo` |
| 답변 생성, SSE 전송 | `rag/answer.py` → `api/v1/chat.py` |
| 인용 확인 | `rag/citations.py` |
| 대화·답변 저장, "근거 없음" 기록 (회원) | `chat_service` → `message_repo` |
| 게스트 질문의 날짜별 숫자, "질문함" 표시 (회원·게스트) | `chat_service` → `guest_repo` |
| 재해 분류 | `classify_service` → `rag/classify.py` |
| 사례 목록·상세 | `case_service` → `case_repo` |
| 지침 그림 자르기, 조문 원문, 폐지 안내 | `source_service` → `chunk_repo` |
| 대화 지우기, 피드백 | `conversation_service`, `feedback_service` |
| 밤 집계, 90일 정리 | `services/cleanup.py` → `visit_stats_repo`, `conversation_repo`, `guest_repo` (실행 방식은 4.8) |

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

    B->>C: POST /api/v1/chat (질문, 쿠키, 회원: 대화 번호 / 게스트: 앞 대화)
    C->>A: 그대로 전달
    A->>A: 현재 사용자 확인(로그인 토큰 또는 게스트 ID), 이용 한도, 형식 확인
    alt 한도를 넘거나 형식이 틀림
        A-->>B: 429(등급별 안내) 또는 400 (LLM을 부르지 않음)
    end
    A->>S: 질문 처리 시작
    opt 회원
        S->>P: 앞 대화의 조건 읽기
        P->>D: SELECT
    end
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
        S->>P: 회원: 저장 (근거 없음 표시) / 게스트: 날짜별 숫자만
    else 근거 있음
        S->>G: 답변 생성 (스트리밍)
        G->>O: 근거와 함께 요청
        loop 조각이 올 때마다
            O-->>G: 답변 조각
            G-->>A: 조각 전달
            A-->>B: SSE token
        end
        S->>G: 인용 확인
        alt 회원
            S->>P: 대화와 답변 저장, 오늘 방문 기록에 질문함 표시
            P->>D: INSERT
        else 게스트
            S->>P: 날짜별 숫자, 오늘 방문 기록에 질문함 표시
        end
        A-->>B: SSE citations (출처 목록, 확인 결과)
        A-->>B: SSE done (회원: 답변 번호)
    end
    Note over A,O: OpenAI 실패나 첫 조각 15초 초과면 SSE error를 보내고, 완료된 답변으로 저장하지 않는다
```

| 번호 | 설명 |
|---|---|
| 3 | 싼 확인(현재 사용자, 이용 한도, 형식)을 비싼 LLM 호출보다 먼저 한다 |
| 앞 대화 | 회원은 DB에서 읽고, 게스트는 화면이 질문과 함께 보낸 앞 대화를 쓴다 (게스트 대화는 서버에 없음, 결정 [34]) |
| 8~10 | 질문 이해는 OpenAI를 한 번 부른다. 실패하면 `rag/llm.py`가 2번까지 다시 시도한다 |
| 11~14 | 조건 거르기와 벡터 검색을 SQL 한 번으로 처리한다 (결정 [17]) |
| 근거 없음 | 답변용 LLM을 부르지 않고 정해진 문장을 보낸다. 관리자 통계를 위해 "근거 없음"을 표시해 저장한다 |
| 조각 반복 | OpenAI가 보내는 조각을 받는 대로 브라우저로 넘긴다. 첫 글자가 3초 안에 나오게 하는 핵심 (결정 [23]) |
| 인용 확인 → 저장 | 답변이 끝나야 인용 번호를 다 알 수 있어서 마지막에 확인하고, 확인까지 끝난 답변을 저장한다. 게스트는 내용을 저장하지 않는다 |
| citations, done | 출처 목록과 확인 결과를 보내고, 마지막에 답변 번호를 보낸다. 화면은 이 번호로 피드백을 남긴다. 게스트는 저장된 답변이 없어 번호가 없고 피드백도 없다 |

SSE 이벤트는 API 명세서에서 정했다 (2026-12-08). 순서는 `[notice] → token × N → citations → done`이고, 도중에 실패하면 `error`로 끝난다.

- `notice`: 사고 대응(119 고지와 절차)이나 법 위반 판단 질문(상담 안내)일 때만, 답변보다 먼저 보내는 고정 문구. LLM이 쓰지 않는다. 회원 답변에는 종류(`notice_kind`)만 저장해, 대화를 다시 열 때 서버가 고정 문서에서 다시 채운다 (결정 [38])
- `token`: 답변 조각을 JSON(`{"text": …}`)으로 감싸 보낸다. SSE는 줄바꿈이 구분자라 날 글자로 보내면 답변의 줄바꿈이 잘린다
- `citations`: 출처 목록과 확인 결과. 인용이 없어도 빈 목록으로 항상 보낸다
- `done`: 확인되지 않은 번호를 바꾼 **최종 답변 전문**과 답변 번호(회원), 남은 질문 수. 화면은 흘려 보낸 글자를 최종본으로 바꿔 끼워, 화면과 저장본이 같아진다 (FR-03-4)
- `error`: 서버 쪽 실패면 질문·답변을 저장하지 않고 한도에서 되돌린다. 사용자가 연결을 끊은 경우는 되돌리지 않는다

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
    Note over B,F: OpenAI와 DB를 거치지 않으므로 둘이 멈춰도 동작하고, 이용 한도에 세지 않는다 (모든 등급)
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
| 401 | `UNAUTHORIZED` | 로그인 필요: 게스트가 대화 목록·피드백을 요청, 토큰 만료·폐기, 로그인 실패 | FR-01, FR-02 5번, FR-14 |
| 403 | `FORBIDDEN` | 권한 없음 (관리자 화면, 2순위) | FR-14 |
| 404 | `NOT_FOUND` | 없는 것, 또는 남의 것 (있는지조차 알려 주지 않음) | FR-05 5번, FR-08·09·13 |
| 413 | `PAYLOAD_TOO_LARGE` | 업로드 크기 초과 (2순위) | FR-11, FR-12 |
| 429 | `RATE_LIMITED` | 이용 한도 초과. `Retry-After`로 다시 쓸 수 있는 시각을 알리고, 응답에 등급, 다음 등급의 하루 한도, 안내 종류를 담아 화면이 가입·유료 안내를 고르게 함 (한도 숫자를 화면에 박아 두지 않음) | FR-15, FR-12, PRD 7장 |
| 503 | `UPSTREAM_UNAVAILABLE` | OpenAI가 다시 시도 후에도 실패 (스트리밍이 아닌 요청, 예: 재해 분류) | PRD 7장 신뢰성 |
| 500 | `INTERNAL_ERROR` | 예상하지 못한 오류. 내부 내용(파일 경로, SQL 등)은 보여 주지 않고 `request_id`만 줌 | |

스트리밍 중에 생긴 오류는 HTTP 상태를 바꿀 수 없으므로 SSE `error` 이벤트에 같은 `code`, `message`를 담아 보낸다.

### 4.2 사용자 확인: 게스트 ID와 로그인

요청마다 `deps.py`가 "누구인가"를 정한다. **로그인 토큰이 있으면 회원(등급 포함), 없으면 게스트**다 (결정 [34]).

**쿠키 세 개 (모두 같은 설정)**

| 쿠키 | 담는 것 | 유효 기간 | 쓰는 곳 |
|---|---|---|---|
| 게스트 ID | 무작위 UUID(버전 4) | 90일, 요청마다 다시 90일로 연장 | 게스트 이용 한도, 방문 기록 (결정 [33]). 로그인해도 지우지 않음 (회원 방문도 이 브라우저 줄에 계정 ID를 더해 기록) |
| access 토큰 | 서명된 JWT (계정 ID, 만료) | 1시간 | 회원 확인. 서버는 서명만 확인 (DB 안 봄) |
| refresh 토큰 | 무작위 문자열 | 7일 | 인증 주소에만 보냄 (`Path=/api/v1/auth`: 연장·로그아웃에 필요, 결정 [35] 변경). 서버에 해시로 기록해 로그아웃 때 폐기 |

- `HttpOnly`: 화면의 자바스크립트가 읽을 수 없음 → 악성 스크립트(XSS)가 빼 가기 어려움
- `Secure`: HTTPS에서만 보냄
- `SameSite=Lax`: 다른 사이트에서 몰래 보내는 쓰기 요청(CSRF)에 쿠키가 붙지 않음
- **access 토큰도 쿠키에 둔다 (결정 [35])**: 화면 메모리에 두면 새로고침마다 다시 받아야 하고, XSS가 있으면 읽힌다. 쿠키로 두면 게스트 ID와 같은 방식이라 단순하다. 쓰기 요청은 SameSite=Lax로 막고, 상태를 바꾸는 요청은 GET으로 만들지 않는다
- **확인**: 게스트 ID 형식이 UUID가 아니면 400. 대화·답변·피드백은 회원만 쓰고, 열거나 바꿀 때는 항상 주인이 이 계정인지 확인해 아니면 404. 게스트가 요청하면 401
- **지워진 계정**: access 토큰은 서명만 확인하므로, 회원 요청은 등급을 읽을 때 계정이 실제로 있는지도 확인한다. 탈퇴한 계정의 남은 토큰은 401 (결정 [36])
- **화면과 같은 주소**: Caddy가 화면과 `/api`를 같은 도메인으로 내보내므로 쿠키가 그대로 붙고 CORS 설정이 필요 없다. 로컬 개발은 Vite의 프록시로 같은 효과를 낸다
- 토큰과 게스트 ID의 차이(왜 하나는 서버에 기록하고 하나는 안 하나)는 결정 [20], [33]

### 4.3 이용 한도 (등급별)

| 무엇을 세나 | 한도 | 넘으면 |
|---|---|---|
| 분당 요청 (모든 등급) | 5회 | 429, 잠시 후 |
| 하루 질문 (재해 분류 포함) | 게스트 5회 / 무료 회원 20회 / 유료 회원 100회 | 429 + 게스트는 가입 안내, 무료는 유료 안내, 유료는 내일 다시 (FR-15) |
| IP별 하루 | 설정값 | 429. 게스트가 쿠키를 지워 한도를 다시 받는 것을 일부 막음 |
| 서비스 전체 하루 | 60회 | 429, 모든 등급. 예산 안전장치 (PRD 7장) |
| 사진 분석 (2순위) | 게스트 하루 1번 / 무료 회원 총 5번 / 유료 하루 한도 | FR-12. 무료 회원 총 5번은 DB에 저장 (ERD에서 정함) |

- **어디에 세나**: 하루·분당 숫자는 백엔드 서버의 메모리. 한도는 LLM을 부르기 전 요청마다 확인해야 해서 DB를 매번 읽지 않는다. 서버가 한 대이고, IP를 DB에 남기지 않는다는 원칙(PRD 7장)과 맞는다. (관리자 통계용 게스트 질문 수는 따로 DB에 쌓는다, 4.8)
- **누구 기준**: 회원은 계정 ID, 게스트는 게스트 ID. 하루는 한국 시간 자정에 초기화
- **어떤 요청에 거나**: LLM을 부르는 요청만 (챗봇 질문, 재해 분류, 2순위 업로드·사진). 사례 검색, 통계, 대화 목록, 피드백, "사고가 났어요" 버튼은 세지 않음
- **넘으면**: LLM을 부르기 전에 429와 `Retry-After`. 응답에 다음 등급 안내 종류를 담는다 (4.1)
- **남은 횟수**: `me` 응답과 질문 응답에 오늘 남은 질문 수를 담아 화면에 보여 준다 (FR-15 5번)
- **값은 설정으로**: 숫자는 코드가 아니라 환경변수로 둔다 (FR-15 6번)
- **한계**: 서버를 다시 켜면 하루 숫자가 0이 된다(마지막 안전장치는 OpenAI 사용 한도). 백엔드를 여러 프로세스로 띄우면 프로세스마다 따로 세므로, 백엔드는 프로세스 하나(비동기로 동시 요청 처리)로 띄운다. Redis가 들어오면(2순위) Redis로 옮긴다

### 4.4 설정과 키

- `config.py`가 `.env`(로컬)와 환경변수(서버)에서 읽는다. 키 값은 코드, 로그, 응답, 문서에 출력하지 않는다 (CLAUDE.md 4장)
- 백엔드가 쓰는 설정: OpenAI 키, DB 주소, JWT 서명 키, 등급별 이용 한도 값, OpenAI 시간 제한, 쿠키 설정. 2순위에서 결제대행사 테스트 키
- 법령 API·공공데이터포털 키는 데이터 준비 단계에서만 쓴다. 서비스용 `backend` 컨테이너에는 넣지 않고, 서버에서 수집을 돌릴 때만 그 실행에 환경변수로 넣는다

### 4.5 로그

| 남기는 것 | 남기지 않는 것 |
|---|---|
| 요청 번호(`request_id`), 방법·경로, 응답 상태, 걸린 시간 | 질문·답변 원문 (DB에만 저장, PRD 7장) |
| OpenAI 호출마다 걸린 시간, 토큰 수 (비용 추적) | IP 주소 (PRD 7장) |
| 인용 확인에서 걸러진 번호 수, "근거 없음" 여부 | 게스트 ID 전체 값, API 키 |
| 오류의 종류와 위치 | 사용자가 적은 피드백 이유 원문 |
| 로그인 성공·실패 횟수, 한도 초과 횟수 (등급별) | 이메일, 비밀번호, 토큰 값, 결제 키 |

`request_id`는 오류 응답에도 넣는다. 사용자가 이 번호를 알려 주면 로그에서 그 요청을 찾을 수 있다.

### 4.6 OpenAI 호출

- `rag/llm.py` 한 곳에서만 부른다
- 시간 제한: 첫 조각 15초, 전체 60초 (PRD 7장)
- 다시 시도: 시간 초과, 429, 5xx일 때 간격을 늘려 가며(지수 백오프) 2번까지
- **스트리밍은 첫 조각을 보낸 뒤에는 다시 시도하지 않는다.** 이미 화면에 나간 글자를 되돌릴 수 없어서, 그 뒤의 실패는 SSE `error`로 알린다

### 4.7 DB 연결과 트랜잭션

- 요청마다 DB 세션을 하나 열고, 요청이 끝나면 닫는다 (FastAPI 의존성)
- 저장의 시작과 끝(커밋)은 `services`가 정한다. 예: 대화 지우기는 대화·답변·피드백 삭제를 한 트랜잭션으로 묶어, 일부만 지워지는 일이 없게 한다
- 탈퇴도 한 트랜잭션: 계정, 그 계정의 대화·답변·피드백, refresh 토큰 삭제와 방문 기록의 계정 ID 비우기를 함께 커밋한다. 중간에 실패하면 모두 되돌려 계정만 남거나 대화만 남는 일이 없게 한다 (결정 [36])
- 스트리밍 답변은 끝까지 받고 인용 확인까지 마친 뒤에 한 번에 저장한다 (중단되면 저장하지 않음)

### 4.8 정리 작업

- Docker Compose 안의 **작업 컨테이너**로 실행한다. 백엔드와 같은 이미지를 쓰고, 하루 한 번(한국 시간 새벽 3시) 실행한다
- 하는 일 (`services/cleanup.py`, 이 순서로)
  1. **밤 집계**: 전날(과 지난 실행이 실패해 빠진 날)의 총·회원·게스트 방문자, 새 방문자·재방문자·질문한 방문자 수, 게스트 질문 수, 근거 없음 수(게스트 + 회원 답변), 가입 수를 세어 일별 방문 통계에 저장 (결정 [33]). 회원 방문자는 방문 기록에서 계정 ID가 있는 행의 계정 수, 게스트 방문자는 계정 ID가 없는 행 수. 원본을 지우기 **전에** 해야 한다. 회원 답변(90일 뒤 삭제)과 가입 수(탈퇴하면 줄어듦)도 이때 세어 두어야 지난 숫자가 바뀌지 않는다
  2. **삭제**: 마지막 사용 후 90일 지난 회원 대화(답변·피드백 포함), 90일 지난 방문 기록, 마지막 방문 후 90일 지난 게스트, 만료된 refresh 토큰(발급 후 7일. 로그아웃해 폐기된 토큰도 재사용 감지를 위해 만료까지 남겼다가 이때 지움)
  3. **백업**: DB 백업(`pg_dump`)
- 로그에는 집계한 날짜, 지운 건수, 백업 성공 여부만 남긴다. 백업 파일을 둘 곳은 배포 때 정한다 (PRD 10장)
- 게스트의 오늘 숫자(질문 수, 근거 없음 수)는 낮 동안 메모리에서 세지 않고, 질문이 끝날 때 오늘 방문 기록 줄에 더해 둔다. 그래야 서버를 다시 켜도 집계가 빠지지 않는다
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
        jobs["jobs<br>하루 1번: 밤 집계, 90일 삭제, 백업"]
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
| `backend` | 백엔드 이미지 | FastAPI. 이용 한도를 메모리에서 세므로 프로세스 1개로 실행 (4.3). 시작 전에 DB 구조 변경(Alembic)을 적용 | 없음 |
| `db` | PostgreSQL + pgvector 공식 이미지 | 모든 데이터 저장 | 없음 (밖에서 접속 불가) |
| `jobs` | 백엔드와 같은 이미지 | 하루 한 번 밤 집계(일별 방문 통계), 90일 지난 회원 대화·방문 기록·게스트 삭제, DB 백업 (4.8) | 없음 |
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

2순위 기능(PRD 5.1)은 1순위가 끝난 뒤에 만든다. 그때 1순위를 뜯어고치지 않도록, 들어올 자리를 미리 정해 둔다. 흐름은 [프로세스 플로우](process_flow.md) 8~11번에 있다.
회원가입·로그인(FR-01)은 결정 [34]로 1순위가 되어 이 표에서 빠졌다 (2장, 4.2).

| 2순위 기능 | 새로 생기는 것 | 1순위에서 미리 지킬 것 |
|---|---|---|
| 파일 업로드 분석 (FR-11) | `api/v1/uploads.py`, `worker/`(arq 작업자), Compose의 `redis`·`worker`, 분석 작업 테이블 | 재해 분류를 `rag/classify.py`에 두어 화면 요청과 작업자가 함께 씀. 오류 형식에 413을 미리 넣어 둠 (4.1) |
| 사진 분석 (FR-12) | `rag/vision.py`, 업로드와 같은 작업 구조, 사진 사용 횟수 저장 | 검색과 인용 확인을 `rag/search/`, `rag/citations.py`에 두어 챗봇과 함께 씀. 사진 한도도 `usage_service`에서 셈 (4.3) |
| 관리자 통계 (FR-14) | `api/v1/admin.py`, `services/admin_service.py` | 계정에 운영자 권한 표시 자리. 답변마다 "근거 없음" 여부 (3.1), 피드백 이유 (프로세스 플로우 5.2), 일별 방문 통계 (4.8)를 1순위부터 쌓음 |
| 요금제·테스트 결제 (FR-16) | `api/v1/payments.py`, `services/payment_service.py`, 결제 테이블, 결제대행사 테스트 키 | 계정에 유료 만료 일시 자리 (이용 등급은 저장하지 않고 이 값으로 계산). `usage_service`가 등급을 보고 한도를 고름 (4.3). 만료는 요청 때 확인 (프로세스 플로우 11번) |
| AWS 배포 | 배포 스크립트 또는 GitHub Actions 배포 | 로컬·CI·서버가 같은 Compose 파일을 씀 (5.2) |
| 이용 한도 세는 곳 이동 | Redis에 세기 | 한도 코드를 `usage_service` 한 곳에 두어, 세는 장소만 메모리 → Redis로 바꾸면 되게 함 (4.3) |

**원칙**: 2순위 코드는 미리 만들지 않는다. 다만 1순위 코드가 2순위를 막지 않도록 위의 "미리 지킬 것"만 지킨다. 쓰이지 않는 부품을 미리 넣으면 Compose·테스트·배포만 복잡해지기 때문이다 (결정 [19]의 이유와 같음).
