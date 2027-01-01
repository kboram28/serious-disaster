# ERD: 산업재해 RAG 챗봇 V3

> **이 문서에 대해**
> 데이터 모델링 산출물(엔티티 정의서, 속성 정의서, 관계 정의서, 코드 정의서, 용어 사전)은 비공개 엑셀 작업본으로 만들었다.
> 이 문서는 그 내용을 GitHub에서 읽을 수 있게 줄인 **요약본**이다. 칸마다의 길이, 기본값, 근거 요구사항 같은 자세한 정의는 엑셀에 있다.
> 실제 테이블은 이 문서를 기준으로 SQLAlchemy 모델과 Alembic 마이그레이션으로 만든다. 모델을 바꾸면 엑셀과 이 문서를 먼저 고친다.
> `결정 [번호]`는 [결정 기록](../decisions.md), `FR-번호`는 [PRD](PRD.md)의 기능 번호다.

| 항목 | 내용 |
|---|---|
| 버전 | 1.2 |
| 작성일 | 2026-12-08 |
| 고친 내용 | 1.1 (2026-12-09): `messages.notice_kind` 추가 (결정 [38])<br>1.2 (2027-01-01): 이메일 인증 (`accounts.email_verified_at`, 테이블 `email_verifications`, 결정 [41]), 답변 잘림 표시 (`messages.truncated`, 결정 [40]), 소셜 로그인 자리 (`accounts.password_hash`를 선택으로, 2순위 테이블 `social_accounts`, 결정 [42]) |
| DB | PostgreSQL + pgvector (결정 [17]) |
| 테이블 | 19개 (1순위 16개, 2순위 3개: `analysis_jobs`, `payments`, `social_accounts`) |
| 관련 문서 | [PRD](PRD.md), [프로세스 플로우](process_flow.md), [시스템 설계](system_design.md) |

## 1. ERD

- 실선은 **식별 관계**(부모의 식별자가 자식 식별자의 일부), 점선은 **비식별 관계**다.
- 타입은 PostgreSQL 기준이다. `(선택)`은 비어 있어도 되는 칸(NULL 허용)이다.
- `citations`(인용)가 가리키는 근거(`cases`, `guide_chunks`, `law_chunks`)에는 외래 키가 없어서 선을 그리지 않았다 (3.2 참고).

```mermaid
erDiagram
    accounts ||..o{ refresh_tokens : "발급"
    accounts ||..o{ email_verifications : "인증 요청"
    accounts ||..o{ conversations : "가짐"
    conversations ||..|{ messages : "담음"
    messages ||..o| feedbacks : "평가받음"
    messages ||..o{ citations : "인용함"
    guests ||--|{ visits : "남김"
    accounts |o..o{ visits : "로그인한 날"
    guides ||..|{ guide_chunks : "나뉨"
    guides ||--o{ guide_figures : "가짐"
    guides |o..o{ guides : "대체"
    guide_chunks ||--o{ guide_chunk_figures : "보여줌"
    guide_figures ||--o{ guide_chunk_figures : "나옴"
    accounts ||..o{ payments : "결제"
    accounts ||..o{ social_accounts : "연결"
    accounts |o..o{ analysis_jobs : "요청"
    guests |o..o{ analysis_jobs : "요청"
    accounts {
        bigint id PK "계정 ID"
        varchar email UK "이메일"
        varchar password_hash "비밀번호 해시 (선택)"
        varchar role "권한"
        timestamptz paid_until "유료 만료 일시 (선택)"
        timestamptz email_verified_at "이메일 인증 일시 (선택)"
        timestamptz created_at "만든 일시"
        timestamptz updated_at "바뀐 일시"
    }
    refresh_tokens {
        bigint id PK "토큰 ID"
        bigint account_id FK "계정 ID"
        varchar token_hash UK "토큰 해시"
        timestamptz created_at "발급 일시"
        timestamptz expires_at "만료 일시"
        timestamptz revoked_at "폐기 일시 (선택)"
    }
    email_verifications {
        bigint id PK "인증 요청 ID"
        bigint account_id FK "계정 ID"
        varchar token_hash UK "토큰 해시"
        timestamptz created_at "보낸 일시"
        timestamptz expires_at "만료 일시"
        timestamptz used_at "쓴 일시 (선택)"
    }
    guests {
        uuid id PK "게스트 ID"
        timestamptz created_at "처음 방문 일시"
        timestamptz last_visited_at "마지막 방문 일시"
    }
    visits {
        uuid guest_id PK, FK "게스트 ID"
        date visit_date PK "방문 날짜"
        bigint account_id FK "계정 ID (선택)"
        boolean asked "질문함"
        int guest_question_count "게스트 질문 수"
        int no_evidence_count "근거 없음 수"
        timestamptz created_at "만든 일시"
    }
    conversations {
        uuid id PK "대화 ID"
        bigint account_id FK "계정 ID"
        varchar title "제목"
        timestamptz created_at "만든 일시"
        timestamptz last_used_at "마지막 사용 일시"
    }
    messages {
        uuid id PK "메시지 ID"
        uuid conversation_id FK "대화 ID"
        varchar kind "종류"
        text content "내용"
        jsonb understanding "이해한 조건 (선택)"
        boolean no_evidence "근거 없음 (선택)"
        boolean truncated "잘림 (선택)"
        varchar notice_kind "고정 안내 종류 (선택)"
        timestamptz created_at "만든 일시"
    }
    cases {
        varchar id PK "사례 번호"
        varchar source "출처"
        varchar accident_type "재해 유형"
        varchar related_type "연관 유형"
        varchar industry "업종"
        varchar industry_detail "업종 세부 (선택)"
        varchar work_category "작업 분류 (선택)"
        varchar work "작업 (선택)"
        varchar cause_object "기인물"
        text overview "사고 개요"
        text cause "재해 유발 요인"
        text prevention "예방 대책"
        varchar sido "시도 (선택)"
        varchar sigungu "시군구 (선택)"
        int year "연도 (선택)"
        varchar labeled_by "라벨 출처"
        vector embedding "임베딩"
        timestamptz created_at "만든 일시"
    }
    guides {
        varchar id PK "지침 번호"
        varchar name "이름"
        varchar field_code "분야 코드"
        varchar bundle "묶음"
        date published_date "공표일"
        varchar pdf_url "PDF 링크"
        boolean is_abolished "폐지 여부"
        date abolished_date "폐지일 (선택)"
        varchar replaced_by FK "대체 지침 번호 (선택)"
        timestamptz created_at "만든 일시"
    }
    guide_chunks {
        varchar id PK "조각 ID"
        varchar guide_id FK "지침 번호"
        varchar section "위치"
        text content "본문"
        int start_page "시작 쪽"
        vector embedding "임베딩"
        timestamptz created_at "만든 일시"
    }
    law_chunks {
        varchar id PK "조각 ID"
        varchar law_name "법령명"
        varchar kind "종류"
        varchar label "표기"
        varchar part "부분 (선택)"
        varchar title "제목"
        varchar section "위치"
        varchar related_text "관련 조문 (선택)"
        text content "본문"
        date effective_date "시행일자"
        varchar original_url "원문 링크 (선택)"
        vector embedding "임베딩"
        timestamptz created_at "만든 일시"
    }
    guide_figures {
        varchar guide_id PK, FK "지침 번호"
        int figure_no PK "그림 번호"
        varchar title "제목"
        int page "쪽"
        varchar crop_mode "방식"
        real x0 "왼쪽 좌표"
        real top "위쪽 좌표"
        real x1 "오른쪽 좌표"
        real bottom "아래쪽 좌표"
        int dpi "해상도"
        timestamptz created_at "만든 일시"
    }
    analysis_jobs {
        uuid id PK "작업 ID"
        bigint account_id FK "계정 ID (선택)"
        uuid guest_id FK "게스트 ID (선택)"
        varchar kind "종류"
        varchar status "상태"
        jsonb result_summary "결과 요약 (선택)"
        varchar fail_reason "실패 이유 (선택)"
        timestamptz created_at "만든 일시"
        timestamptz finished_at "완료 일시 (선택)"
    }
    feedbacks {
        bigint id PK "피드백 ID"
        uuid message_id FK, UK "메시지 ID"
        varchar rating "평가"
        varchar reason_kind "이유 종류 (선택)"
        text reason_text "이유 글 (선택)"
        timestamptz created_at "만든 일시"
        timestamptz updated_at "바뀐 일시"
    }
    daily_visit_stats {
        date stat_date PK "날짜"
        int member_visitors "회원 방문자"
        int guest_visitors "게스트 방문자"
        int new_visitors "새 방문자"
        int returning_visitors "재방문자"
        int asked_visitors "질문한 방문자"
        int guest_question_count "게스트 질문 수"
        int no_evidence_count "근거 없음 수"
        int signup_count "가입 수"
        timestamptz created_at "만든 일시"
    }
    payments {
        varchar id PK "주문 번호"
        bigint account_id FK "계정 ID"
        int amount "금액"
        varchar status "상태"
        varchar payment_key UK "결제 키 (선택)"
        timestamptz approved_at "승인 일시 (선택)"
        timestamptz created_at "만든 일시"
    }
    social_accounts {
        bigint id PK "소셜 계정 ID"
        bigint account_id FK "계정 ID"
        varchar provider "제공자"
        varchar provider_user_id "제공자 쪽 사용자 번호"
        timestamptz created_at "연결 일시"
    }
    citations {
        bigint id PK "인용 ID"
        uuid message_id FK "메시지 ID"
        varchar evidence_kind "근거 종류"
        varchar evidence_id "근거 번호"
        int position "인용 순서"
        boolean verified "확인됨"
        timestamptz created_at "만든 일시"
    }
    guide_chunk_figures {
        varchar chunk_id PK, FK "조각 ID"
        varchar guide_id PK, FK "지침 번호"
        int figure_no PK, FK "그림 번호"
        timestamptz created_at "만든 일시"
    }
```

## 2. 테이블 요약

### 2.1 회원과 방문

| 테이블 | 한 행 | PK | 외래 키 (부모 삭제 시) | 보관 |
|---|---|---|---|---|
| `accounts` 계정 | 가입한 회원 한 명 | `id` (숫자) | | 탈퇴할 때까지 (결정 [36]). 인증하지 않은 계정은 가입 7일 뒤 삭제 (결정 [41]) |
| `refresh_tokens` 로그인 토큰 | 기기 하나에 발급한 refresh 토큰 | `id` (숫자) | `account_id` → accounts (같이 삭제) | 만료(7일)까지. 로그아웃해도 만료까지 남겨 재사용 감지 |
| `email_verifications` 이메일 인증 | 인증 메일 한 통의 토큰 | `id` (숫자) | `account_id` → accounts (같이 삭제) | 만료(보낸 뒤 24시간)까지. 다시 보내면 앞 토큰은 바로 삭제 |
| `guests` 게스트 | 게스트 ID를 받은 브라우저 하나 (회원 브라우저 포함) | `id` (UUID) | | 마지막 방문 후 90일 |
| `visits` 방문 기록 | 브라우저 하나의 하루 방문 | `guest_id` + `visit_date` | `guest_id` → guests (같이 삭제)<br>`account_id` → accounts (NULL로) | 90일. 지우기 전에 밤 집계 |
| `daily_visit_stats` 일별 방문 통계 | 하루의 방문 합계 | `stat_date` | 없음 (집계 테이블) | 계속 (ID가 없음) |

### 2.2 대화

| 테이블 | 한 행 | PK | 외래 키 (부모 삭제 시) | 보관 |
|---|---|---|---|---|
| `conversations` 대화 | 회원이 시작한 대화 하나 | `id` (UUID) | `account_id` → accounts (같이 삭제) | 마지막 사용 후 90일, 직접 삭제, 탈퇴 |
| `messages` 메시지 | 질문 또는 답변 하나 | `id` (UUID) | `conversation_id` → conversations (같이 삭제) | 대화와 같음 |
| `citations` 인용 | 답변 하나가 인용한 근거 하나 | `id` (숫자) | `message_id` → messages (같이 삭제)<br>근거는 `evidence_kind` + `evidence_id` (외래 키 없음) | 대화와 같음 |
| `feedbacks` 피드백 | 답변 하나에 남긴 평가 | `id` (숫자) | `message_id` → messages (같이 삭제, 중복 금지) | 대화와 같음 |

### 2.3 근거 데이터 (읽기 전용, 스크립트가 적재)

| 테이블 | 한 행 | PK | 외래 키 (부모 삭제 시) | 건수 |
|---|---|---|---|---|
| `cases` 재해 사례 | 사고 하나 | `id` (사례 번호) | | 6,441 (평가용 100건 제외) |
| `guides` 지침 | KOSHA GUIDE 하나 | `id` (지침 번호) | `replaced_by` → guides (NULL로, 대체 지침) | 1,039 |
| `guide_chunks` 지침 조각 | 검색·인용 단위 조각 | `id` (조각 ID) | `guide_id` → guides (삭제 막기) | 26,766 |
| `guide_figures` 지침 그림 | 지침 안의 그림 하나 | `guide_id` + `figure_no` | `guide_id` → guides (삭제 막기) | 2,678 |
| `guide_chunk_figures` 조각-그림 연결 | 조각 하나에 나오는 그림 하나 | `chunk_id` + `guide_id` + `figure_no` | `chunk_id` → guide_chunks (같이 삭제)<br>(`guide_id`, `figure_no`) → guide_figures (같이 삭제) | 3,080 |
| `law_chunks` 조문 | 조문·별표 하나 (긴 것은 부분) | `id` (조각 ID) | | 721 (기준규칙) |

### 2.4 2순위

| 테이블 | 한 행 | PK | 외래 키 (부모 삭제 시) | 남은 결정 |
|---|---|---|---|---|
| `analysis_jobs` 분석 작업 | 엑셀·사진 분석 요청 하나 | `id` (UUID) | `account_id` → accounts, `guest_id` → guests (같이 삭제, 둘 중 하나는 있어야 함) | 보관 기간, 행별 결과를 따로 둘지 |
| `payments` 결제 | 테스트 결제 한 건 | `id` (주문 번호) | `account_id` → accounts (미정) | 탈퇴 때 결제 기록 처리 (PRD 10장) |
| `social_accounts` 소셜 계정 | 계정에 연결된 소셜 로그인 하나 (제공자 + 제공자 쪽 사용자 번호는 중복 금지) | `id` (숫자) | `account_id` → accounts (같이 삭제) | 같은 이메일의 기존 계정과 합칠지, 이메일을 주지 않는 제공자, 탈퇴 재확인 (PRD 10장) |

## 3. 설계 결정

### 3.1 공통 규칙

| 규칙 | 내용 | 이유 |
|---|---|---|
| ID 타입 | URL·쿠키로 밖에 나가는 ID는 UUID (게스트, 대화, 메시지, 분석 작업). 안에서만 쓰는 ID는 자동 증가 숫자 (계정, 토큰, 이메일 인증, 인용, 피드백) | 숫자 ID가 URL에 보이면 다음 번호를 추측하기 쉽다. 주인 확인(404)에 한 겹을 더한다. 계정 ID는 JWT에 들어가지만 서명 때문에 바꿀 수 없어 숫자로 둔다 |
| 시각 | 일시는 UTC(`timestamptz`)로 저장하고 화면에서 한국 시간으로 바꾼다. 날짜(`visit_date`, `stat_date`)는 한국 날짜 | 이용 한도가 한국 자정에 초기화된다 (FR-15) |
| 삭제 | 삭제 표시 칸 없이 실제로 지운다. `created_at`은 모든 테이블, `updated_at`은 값이 바뀌는 테이블에만 | 탈퇴·대화 삭제는 "바로 삭제"로 정했다 (결정 [36], FR-05) |
| 이름 | 테이블은 복수형 소문자, PK는 `id`, 외래 키는 `<테이블 단수>_id`, 일시 `_at`, 날짜 `_date`, 개수 `_count` | 같은 한글은 같은 영문으로 (용어 사전) |
| 코드 값 | 직접 정한 목록은 영어 대문자(`QUESTION`, `APPROVED`). 데이터에서 온 분류(재해 유형, 업종 등)는 원본 한글 값 그대로 | V2.2의 분류 라벨과 평가가 한글 값을 쓴다. 변환하다 틀릴 위험을 피한다 |

### 3.2 답변의 인용은 연결 테이블로, 근거에는 외래 키를 걸지 않는다

- 답변 하나는 사례·지침 조각·조문을 여러 개 인용하고, 같은 근거가 여러 답변에 인용된다 (N:M). 메시지에 목록으로 넣으면 한 칸에 값이 여러 개라 제1정규형을 어긴다. 그래서 `citations`로 풀었다.
- 연결 테이블로 두면 "자주 인용된 근거", "확인되지 않은 근거 수"(FR-03 4번, FR-14)를 SQL로 바로 셀 수 있다.
- 근거는 세 종류라서 `evidence_kind` + `evidence_id`로 가리킨다. 외래 키를 걸지 않는 이유는, LLM이 지어낸 번호("확인되지 않은 근거")는 DB에 없을 수 있고, 그래도 기록은 남겨야 하기 때문이다.
- 대신 DB가 번호를 검증하지 않으므로, 근거 데이터를 다시 적재할 때 사례 번호·조각 ID를 바꾸지 않는다.

### 3.3 조각과 그림은 연결 테이블로, 여기는 외래 키를 건다

- 조각 하나에 그림이 여러 개, 그림 하나가 여러 조각에 나온다 (그림 335개가 최대 7개 조각에). 원본 CSV의 `1;2` 목록을 `guide_chunk_figures`로 펼쳤다.
- 조각이 가리키는 그림은 모두 실제로 있어서 외래 키를 건다. 인용(3.2)과 반대인 경우다.
- 그림의 PK가 (`guide_id`, `figure_no`) 두 칸이라 외래 키도 두 칸이다. 그래서 `guide_id`는 `chunk_id`로 정해지는 값이지만 연결 테이블에 둔다.

### 3.4 이용 등급은 저장하지 않고 계산한다

- `accounts.paid_until`이 지금보다 뒤면 유료, 비었거나 지났으면 무료다. 게스트는 로그인하지 않은 사용자다.
- 등급 칸을 따로 두면 만료 뒤 "등급은 유료, 만료 일시는 어제"처럼 두 칸이 어긋날 수 있고(갱신 이상), 매일 등급을 바꾸는 작업이 필요하다.
- 요금제가 여러 개가 되거나 기간 없는 등급이 생기면 그때 칸이나 테이블을 추가한다.

### 3.5 방문은 브라우저 기준으로 하루 한 줄

- 게스트 ID는 이름과 달리 회원 브라우저도 받는다. 방문 기록의 열쇠는 `guest_id` + `visit_date`이고, 로그인했으면 `account_id`를 채운다 (결정 [33], FR-17).
- 게스트로 왔다가 그날 로그인하면 같은 줄에 `account_id`를 채운다. 그래서 `account_id`는 식별자에 넣지 않는다.
- 원본이 줄거나 지워지는 숫자는 밤 집계 때 `daily_visit_stats`에 남긴다: 방문 기록(90일 삭제), 회원 답변의 근거 없음(대화 90일 삭제), 가입 수(탈퇴하면 줄어듦).

### 3.6 정규화와 일부러 남긴 중복

제1·2·3정규형으로 점검했다. 아래 여섯 곳은 형식상 이행 종속이지만, 이상 현상이 생기지 않거나 성능·정책 때문에 일부러 남겼다 (반정규화).

| 테이블.칸 | 종속 | 남긴 이유 |
|---|---|---|
| `cases.industry` | 업종 세부 → 업종 | 읽기 전용. 업종 세부가 60% 비어 있음. 업종으로 바로 거름 |
| `law_chunks.effective_date` | 법령명 → 시행일자 | 읽기 전용. 법령 단위로 통째 교체. 부칙으로 조문마다 다를 수도 있음. 그래서 "법령" 테이블을 따로 두지 않음 |
| `guides.bundle` | 분야 코드 → 묶음 | 읽기 전용. 묶음으로 검색 범위를 거름 |
| `conversations.title`, `last_used_at` | 메시지에서 계산 가능 | 목록을 열 때마다 메시지를 읽지 않으려고. 90일 삭제 기준 |
| `refresh_tokens.expires_at` | 발급 일시 + 7일 | 정책이 바뀌어도 이미 발급한 토큰의 만료를 지키려고 |
| `guide_chunk_figures.guide_id` | 조각 ID로 정해짐 | 그림을 가리키는 두 칸 외래 키에 필요 |

계산할 수 있는 값 중 위 목록에 없는 것은 저장하지 않는다: 이용 등급, 총 방문자(회원 + 게스트), 누적 방문자, 조각·조문의 글자 수.

### 3.7 이메일 인증, 비밀번호 없는 계정, 잘린 답변

- **인증했는지는 일시 한 칸으로**: `accounts.email_verified_at`이 비어 있으면 인증 전이고 로그인할 수 없다 (결정 [41]). 여부(예/아니오) 대신 일시를 두면 언제 인증했는지가 남아, 가입 수를 인증한 날 기준으로 셀 수 있다.
- **토큰은 계정 칸이 아니라 따로**: 인증 메일의 토큰은 `email_verifications`에 해시만 저장한다 (refresh 토큰과 같은 방식). 토큰마다 만료 시각과 쓴 시각이 있고, 다시 보내면 새 토큰이 생기기 때문이다. 토큰 원문은 메일로만 나간다.
- **비밀번호 해시는 비어 있을 수 있다**: 2순위 소셜 로그인 회원은 비밀번호가 없다 (결정 [42]). 1순위에서는 항상 채워진다. `social_accounts`는 2순위에 만든다.
- **잘린 답변**: `messages.truncated`는 답변이 길이 상한에 걸려 끊겼는지다 (결정 [40]). 답변 메시지에만 채우고, 대화를 다시 열 때 안내를 보이는 데 쓴다.

## 4. 아직 정하지 않은 것

| 항목 | 언제 |
|---|---|
| 인덱스 (pgvector HNSW 여부, 자주 거르는 칸) | 검색 측정 후, 테이블 정의서에서 (PRD 10장) |
| 키워드 검색(BM25)용 칸이나 인덱스 | 검색 방식 실험 후 (결정 [18]) |
| `analysis_jobs`의 보관 기간과 행별 결과 테이블, 사진 사용 횟수를 어디서 셀지 | 2순위 설계 |
| `payments`를 탈퇴 때 지울지 계정 없이 남길지, 요금제 테이블 | 2순위 설계 (PRD 10장) |
| `social_accounts`: 같은 이메일의 기존 계정과 합칠지, 제공자가 이메일을 주지 않을 때 `accounts.email`을 필수로 둘지 | 2순위 설계 (PRD 10장, 결정 [42]) |
