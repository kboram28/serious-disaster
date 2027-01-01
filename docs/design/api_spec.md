# API 명세서: 산업재해 RAG 챗봇 V3

> **이 문서에 대해**
> API 명세는 엑셀 양식(비공개 작업본)으로 작성했고, 이 문서는 그 내용을 GitHub에서 읽을 수 있게 Markdown으로 옮긴 것이다.
> 칸의 내용은 엑셀과 같다. API를 바꿀 때는 엑셀을 먼저 고치고 이 문서를 다시 만든 뒤 코드(`backend/app/schemas/`)를 고친다. 명세에 없는 엔드포인트·칸은 만들지 않는다.
> `결정 [번호]`는 [결정 기록](../decisions.md), `FR-번호(n번)`은 [PRD](PRD.md)의 기능과 완료 조건 번호다. `👤 날짜`는 사람이 정한 날이다.

| 항목 | 내용 |
|---|---|
| 버전 | 1.3 |
| 작성일 | 2026-12-08 |
| 고친 내용 | 1.1 (2026-12-09): 대화 열기에 `messages[].notice` 추가, 챗봇 질문의 notice를 저장 (결정 [38], 화면 설계 S01에서 발견)<br>1.2 (2027-01-01): 무료 회원 하루 한도 20 → 5 (게스트와 같음). 429의 `next_action`에서 `SIGNUP`을 없애고 게스트는 `TOMORROW`. 예시 값 변경 (결정 [39]). 서비스 전체 하루 한도 초과는 `WAIT`가 아니라 `TOMORROW` (자정에 풀리는 한도, 4장·프로세스 플로우와 맞춤)<br>1.3 (2027-01-01): 이메일 인증 (결정 [41]): 회원가입이 로그인 쿠키를 주지 않고 인증 메일을 보냄, 이메일 인증 확인·인증 메일 다시 보내기 API 추가 (21·22번), 로그인에 403 `EMAIL_NOT_VERIFIED`, 오류 코드 2개. 답변 길이 상한 (결정 [40]): `done.truncated`, `messages[].truncated`. 2순위 목록에 소셜 로그인 2개 (결정 [42]), 2순위 번호를 21~27 → 23~29로 옮김 |
| 기준 주소 | `/api/v1` (아래 경로는 모두 이 뒤에 붙음) |
| API 수 | 1순위 22개 (상세 포함), 2순위 9개 (목록만, 2순위 설계 때 상세) |
| 관련 문서 | [PRD](PRD.md), [프로세스 플로우](process_flow.md), [시스템 설계](system_design.md), [ERD](erd.md) |

## 1. 공통 규칙

모든 API에 똑같이 적용한다. API마다 다른 내용은 3장에 적는다.

| 항목 | 규칙 | 이유·근거 |
|---|---|---|
| **주소 앞부분** | /api/v1  (예: /api/v1/conversations) | 버전을 주소에 넣어, 나중에 바뀐 API를 /api/v2로 따로 낼 수 있게 함 (시스템 설계 2장 api/v1) |
| **칸 이름** | snake_case (created_at) | DB·Python·용어 사전과 같아 변환이 필요 없음 (👤 2026-12-08) |
| **본문 형식** | 요청·응답 본문은 JSON (UTF-8). 챗봇 답변만 SSE (text/event-stream) | 시스템 설계 3.1, 결정 [23] |
| **인증** | 쿠키 3개: 게스트 ID, access 토큰, refresh 토큰. 모두 HttpOnly·Secure·SameSite=Lax. 화면이 토큰을 직접 다루지 않음.<br>게스트 ID가 없으면 서버가 발급. refresh 쿠키는 Path=/api/v1/auth (연장·로그아웃에서 씀)<br>게스트 ID가 UUID 형식이 아니면 모든 API가 400 (FR-02-4) | 결정 [35] (2026-12-08 변경), 시스템 설계 4.2 |
| **오류 형식** | {"error": {"code": "RATE_LIMITED", "message": "…", "request_id": "…"}}. 코드 목록은 4장 | 시스템 설계 4.1 |
| **검증 오류 상태** | 형식이 틀린 입력은 400 (FastAPI 기본 422 대신) | 시스템 설계 4.1 |
| **이용 한도 응답** | 넘으면 429 + Retry-After 헤더(초). 오류 본문에 칸 3개를 더함:<br>error.tier = GUEST / FREE / PAID<br>error.next_limit = 다음 등급의 하루 한도 (예: 무료 회원이 넘으면 100). TOMORROW·WAIT면 null<br>error.next_action = UPGRADE(유료 안내, 무료 회원) / TOMORROW(내일 다시, 게스트·유료 회원의 하루 한도와 서비스 전체 하루 한도) / WAIT(잠시 후, 분당 한도) | FR-15, 시스템 설계 4.3. next_limit: 화면에 숫자를 박아 두면 설정값을 바꿨을 때(FR-15-6) 문구만 틀림 (👤 2026-12-08). SIGNUP을 없앰: 가입해도 한도가 같음 (결정 [39], 👤 2027-01-01). UPGRADE를 받아도 요금제 화면(2순위)이 생길 때까지 화면은 '내일 다시'만 보임 |
| **일시 형식** | ISO 8601 UTC 문자열 (2026-12-08T03:00:00Z). 날짜만은 2026-12-08. 한국 시간 변환은 화면이 함 | DB가 UTC로 저장 (ERD 공통 규칙). 서버는 시간대를 다루지 않고 표시만 화면이 맡음 (👤 2026-12-08) |
| **목록 나누기** | 페이지 번호: ?page=1&size=20 (기본 20, 최대 100). 응답 {items, total, page, size} | 사례 검색은 쪽 이동과 전체 건수가 필요 (FR-09-1·2). 대화 목록도 같은 방식으로 통일 (👤 2026-12-08) |
| **빈 값** | 값이 없으면 null로 보냄. 칸을 빼지 않음 | 응답 모양이 항상 같아 화면 타입이 단순 (👤 2026-12-08) |
| **SSE 이벤트** | 이름: notice, token, citations, done, error. data는 JSON 한 줄. 순서: [notice] → token × N → citations → done (실패면 error로 끝) | 이벤트마다 담는 내용은 3.7 챗봇 질문 (👤 2026-12-08). 시스템 설계 3.1 |
| **중첩 칸 표기** | 객체 안의 칸은 점(guide.name), 목록 안의 칸은 [](items[].id)으로 적음 | 시트는 한 줄에 칸 하나라 위치를 이렇게 구분. Pydantic의 중첩 모델과 1:1로 대응 (👤 2026-12-08) |
| **본문 없는 응답** | 돌려줄 정보가 없으면 204 (본문 없음): 로그인 연장, 로그아웃, 회원 탈퇴, 대화 지우기, 이메일 인증 확인, 인증 메일 다시 보내기 | 결과는 상태 코드와 쿠키로 충분. 빈 JSON {}보다 의도가 분명 (👤 2026-12-08) |
| **내 상태 모양** | 로그인 응답은 내 상태(GET /me)와 같은 모양. 회원가입은 로그인하지 않으므로 다른 모양 (3.1) | 화면이 로그인 직후 /me를 다시 부르지 않고, 응답 타입 하나를 함께 씀 (👤 2026-12-08). 회원가입은 이메일 인증 뒤 로그인하도록 바뀌어 뺌 (결정 [41], 👤 2027-01-01) |
| **이용 등급 값** | GUEST / FREE / PAID. DB에 저장하지 않고 로그인 여부와 유료 만료 일시로 계산한 값 | ERD 3.4 (이용 등급은 계산). API에서만 쓰는 코드 |
| **길이 상한** | 질문·사고 설명 1,000자. 게스트의 앞 대화는 최근 6개 메시지(3번 주고받음)까지, 메시지마다 1,000자. 피드백 이유 500자. 넘으면 400 | PRD 7장 입력 5,000토큰 상한, 긴 본문으로 비용을 키우는 요청 차단. 1,000자·6개는 제안값 (👤 2026-12-08) |
| **주소 속 ID** | ID의 특수문자는 화면이 encodeURIComponent로 인코딩: 지침 조각 A-1-2018#001 → A-1-2018%23001, 조문 기준규칙-제42조 → 한글 인코딩 | #은 인코딩하지 않으면 브라우저가 주소의 끝(조각 식별자)으로 보고 서버에 보내지 않음 |

## 2. API 목록

분류는 `backend/app/api/v1/`의 파일 이름이다. 이용 한도의 "질문 1번"은 하루 질문 한도에서 1번을 쓴다는 뜻이다 (FR-15).

### 2.1 1순위

| No | 분류 | API | 메서드·경로 | 이용 대상 | 이용 한도 | 응답 | 관련 요구사항 |
|---|---|---|---|---|---|---|---|
| 1 | auth | 회원가입 | `POST /auth/signup` | 모두 | 세지 않음 | JSON | FR-01(2·9·10·14·15번), NFR(비밀번호 정책, 이메일 인증) |
| 2 | auth | 로그인 | `POST /auth/login` | 모두 | 세지 않음 | JSON | FR-01(1·3·4·12번), 결정 [20], [35], [41] |
| 3 | auth | 로그인 연장 | `POST /auth/refresh` | 모두 | 세지 않음 | 없음 (204) | FR-01(5번), 결정 [20], [35] |
| 4 | auth | 로그아웃 | `POST /auth/logout` | 회원 | 세지 않음 | 없음 (204) | FR-01(5번), 결정 [20] |
| 5 | auth | 회원 탈퇴 | `POST /auth/withdraw` | 회원 | 세지 않음 | 없음 (204) | FR-01(6·7·8번), 결정 [36] |
| 6 | me | 내 상태 | `GET /me` | 모두 | 세지 않음 | JSON | FR-15, FR-17(1~4번), FR-12(6번), FR-02(3번) |
| 7 | chat | 챗봇 질문 | `POST /chat` | 모두 | 질문 1번 | SSE | FR-02(1·2번), FR-03(1~5번), FR-04(1~4번), FR-05(2번), FR-07(1~4번), FR-08(5번), FR-10(3번), FR-15 |
| 8 | conversations | 대화 목록 | `GET /conversations` | 회원 | 세지 않음 | JSON | FR-05(1·4번), FR-02(5번) |
| 9 | conversations | 대화 열기 | `GET /conversations/{conversation_id}` | 회원 | 세지 않음 | JSON | FR-05(2·5번), FR-13(1번), FR-08(1·2번) |
| 10 | conversations | 대화 지우기 | `DELETE /conversations/{conversation_id}` | 회원 | 세지 않음 | 없음 (204) | FR-05(3번), NFR(대화 기록 보관 기간) |
| 11 | feedback | 피드백 남기기 | `PUT /messages/{message_id}/feedback` | 회원 | 세지 않음 | JSON | FR-13(1~6번) |
| 12 | classify | 재해 분류 | `POST /classify` | 모두 | 질문 1번 | JSON | FR-06(1~4번), FR-15 |
| 13 | cases | 사례 검색 | `GET /cases` | 모두 | 세지 않음 | JSON | FR-09(1·2·4번), FR-06(2번) |
| 14 | cases | 사례 상세 | `GET /cases/{case_id}` | 모두 | 세지 않음 | JSON | FR-09(3·5번), FR-03(1번) |
| 15 | stats | 통계 | `GET /stats` | 모두 | 세지 않음 | JSON | FR-10(1·2·4·5번) |
| 16 | guides | 지침 정보 | `GET /guides/{guide_id}` | 모두 | 세지 않음 | JSON | FR-08(4·6번), 결정 [30] |
| 17 | guides | 지침 조각 원문 | `GET /guide-chunks/{chunk_id}` | 모두 | 세지 않음 | JSON | FR-08(1·3·4번), 결정 [26] |
| 18 | guides | 지침 그림 | `GET /guides/{guide_id}/figures/{figure_no}` | 모두 | 세지 않음 | 이미지 | FR-08(1·3번), 결정 [26] |
| 19 | laws | 조문 원문 | `GET /laws/{law_chunk_id}` | 모두 | 세지 않음 | JSON | FR-08(2·4번), 결정 [27], [28] |
| 20 | incident | 사고 대응 절차 | `GET /incident` | 모두 | 세지 않음 | JSON | FR-07(2·3·5번), 결정 [29] |
| 21 | auth | 이메일 인증 확인 | `POST /auth/verify-email` | 모두 | 세지 않음 | 없음 (204) | FR-01(11·13번), 결정 [41] |
| 22 | auth | 인증 메일 다시 보내기 | `POST /auth/resend-verification` | 모두 | 세지 않음 | 없음 (204) | FR-01(12·13·15번), 결정 [41] |

### 2.2 2순위

1순위가 끝난 뒤 만든다 (PRD 5.1). 지금은 1순위 설계에 주는 영향을 확인하려고 목록만 두었고, 상세는 2순위 설계 때 정한다.

| No | 분류 | API | 메서드·경로 | 이용 대상 | 이용 한도 | 응답 | 관련 요구사항 | 비고 |
|---|---|---|---|---|---|---|---|---|
| 23 | analysis | 분석 요청 | `POST /analysis-jobs` | 모두 | 사진 1번 | JSON | FR-11(1·3·4·5번), FR-12(1~5번), 결정 [19] | multipart 업로드. 접수만 하고 작업 ID를 바로 돌려줌 (백그라운드). 엑셀 이용 대상·한도는 2순위 설계 때. 업로드 보안 꼭 읽기 |
| 24 | analysis | 분석 결과 | `GET /analysis-jobs/{job_id}` | 모두 | 세지 않음 | JSON | FR-11(1·2번), FR-12(1·2번) | 화면을 닫았다 열어도 이어서 봄. 내 작업이 아니면 404 |
| 25 | admin | 운영 통계 | `GET /admin/stats` | 운영자 | 세지 않음 | JSON | FR-14(1·3·4·5·6번), US-19 | 일별 방문 통계 테이블을 읽음 |
| 26 | admin | 문제 답변 목록 | `GET /admin/flagged-messages` | 운영자 | 세지 않음 | JSON | FR-14(2번), US-18 | 질문 내용을 보므로 개인정보 고지 필요 (PRD 7장) |
| 27 | payments | 주문 만들기 | `POST /payments` | 회원 | 세지 않음 | JSON | FR-16(1·3번) | 금액은 서버의 요금제에서 정함. 결제 보안 꼭 읽기 |
| 28 | payments | 결제 승인 | `POST /payments/{order_id}/confirm` | 회원 | 세지 않음 | JSON | FR-16(1~4번) | 금액 대조, 같은 승인 두 번 처리 방지. 결제 보안 꼭 읽기 |
| 29 | payments | 결제 내역 | `GET /payments` | 회원 | 세지 않음 | JSON | FR-16(6번) | '테스트 결제' 안내를 화면에 함께 |
| 30 | auth | 소셜 로그인 시작 | `GET /auth/social/{provider}` | 모두 | 세지 않음 | 없음 (302) | FR-18(1번), 결정 [42] | provider = kakao / google / naver. 확인 값을 함께 보내 돌아올 때 대조. 인증 보안 꼭 읽기 |
| 31 | auth | 소셜 로그인 돌아오기 | `GET /auth/social/{provider}/callback` | 모두 | 세지 않음 | 없음 (302) | FR-18(1·2번), 결정 [42] | 제공자가 브라우저를 GET으로 돌려보내므로 GET. 인증 메일은 보내지 않음. 인증 보안 꼭 읽기 |

## 3. API 상세

- 칸 이름의 점(`guide.name`)은 객체 안의 칸, `[]`(`items[].id`)는 목록 안의 칸이다
- 필수 Y는 항상 들어 있는 칸이다. 응답의 N 칸은 값이 없으면 `null`로 온다 (칸을 빼지 않음)
- 비고의 `테이블.칸`은 [ERD](erd.md)의 DB 칸이다

### 3.1 회원가입: `POST /auth/signup`

이메일·비밀번호로 계정을 만들고 인증 메일을 보낸다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-01(2·9·10·14·15번), NFR(비밀번호 정책, 이메일 인증)
- 설계 메모: 가입해도 로그인되지 않음: 메일의 링크로 인증한 뒤 로그인 (결정 [41], 👤 2027-01-01). 인증하지 않은 계정의 이메일로 다시 가입하면 비밀번호를 바꾸고 메일을 다시 보냄 (FR-01-14). 가입 화면에 '게스트 대화는 옮겨지지 않음' 안내 (FR-01-2). 인증 보안 꼭 읽기

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `email` | string | Y | 로그인에 쓸 이메일 | kim@example.com | 이메일 형식, 254자 이하 | 소문자로 바꿔 저장 (같은 주소가 대소문자로 두 번 가입되지 않게). accounts.email |
| `password` | string | Y | 비밀번호 | s3cure!pass | 영문·숫자·특수문자 2종류 이상이면 10자 이상, 3종류 이상이면 8자 이상. 64자 이하, 영문·숫자·특수문자만 | NFR 비밀번호 정책. bcrypt는 72바이트까지만 쓰므로 64자로 제한. 원문은 저장·로그 금지. 인증 보안 꼭 읽기 |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `email` | string | Y | 인증 메일을 보낸 주소 | kim@example.com |  | 201 Created. 로그인 쿠키를 발급하지 않음. 계정은 인증 전 상태 (accounts.email_verified_at이 비어 있음). 화면은 '메일을 확인해 주세요'로 이동 |
| `verification_expires_at` | datetime | Y | 메일의 링크를 쓸 수 있는 마지막 시각 | 2026-12-09T03:00:00Z | 보낸 때 + 24시간 (설정값) | email_verifications.expires_at. 토큰은 응답에 넣지 않고 메일로만 보냄 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 이메일 형식이 틀리거나 비밀번호가 정책에 맞지 않음 | 어느 칸이 왜 틀렸는지 안내 |
| 409 | `EMAIL_TAKEN` | 이미 인증을 마친 계정이 있는 이메일 | 가입 화면에서는 이메일이 있는지 알려 줄 수밖에 없음. 대신 분당 요청 한도로 대량 확인을 늦춤. 인증 전 계정뿐이면 409가 아니라 201 (FR-01-14) |
| 429 | `RATE_LIMITED` | 분당 요청 한도 초과, 또는 같은 주소로 인증 메일을 1분에 1통·하루 5통 넘게 요청 | next_action = WAIT (분당·1분에 1통) / TOMORROW (하루 5통). FR-01-15 |
| 503 | `UPSTREAM_UNAVAILABLE` | 인증 메일 발송 실패 | 계정은 인증 전 상태로 남음. 다시 가입하거나 인증 메일 다시 보내기(3.22)로 이어감 |

### 3.2 로그인: `POST /auth/login`

이메일·비밀번호를 확인하고 로그인 쿠키(access, refresh)를 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-01(1·3·4·12번), 결정 [20], [35], [41]
- 설계 메모: 틀리면 이메일·비밀번호 중 어느 쪽인지 알려 주지 않음 (FR-01-4). 인증 보안 꼭 읽기

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `email` | string | Y | 가입한 이메일 | kim@example.com | 254자 이하 | 소문자로 바꿔 찾음 |
| `password` | string | Y | 비밀번호 | s3cure!pass | 64자 이하 | 형식 검사만 하고 정책 검사는 하지 않음 (정책이 바뀌어도 기존 회원이 로그인할 수 있게) |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `is_member` | boolean | Y | 로그인한 회원인가 | true |  | 200. Set-Cookie로 access(1시간)·refresh(7일) 쿠키 발급, refresh는 해시로 저장. 오늘 방문 기록에 계정 ID를 붙임 (FR-17-3) |
| `email` | string | N | 회원 이메일. 게스트는 null | kim@example.com |  | accounts.email |
| `role` | string | N | 권한. 게스트는 null | USER | USER, ADMIN (계정 권한) | accounts.role. 운영자 메뉴 표시 (2순위) |
| `tier` | string | Y | 이용 등급 | FREE | GUEST, FREE, PAID | 계산값: 비로그인 GUEST, paid_until이 지금보다 뒤면 PAID, 아니면 FREE |
| `paid_until` | datetime | N | 유료 만료 일시. 유료가 아니면 null |  |  | accounts.paid_until (2순위 결제로 채워짐) |
| `question_limit` | integer | Y | 오늘 질문 한도 | 5 | 게스트 5 / 무료 5 / 유료 100 (설정값) | FR-15-6 |
| `questions_left` | integer | Y | 오늘 남은 질문 수 (재해 분류 포함) | 3 | 0 이상 | FR-15-5. 서버 메모리에서 셈 (시스템 설계 4.3) |
| `resets_at` | datetime | Y | 한도가 다시 차는 시각 (다음 한국 자정) | 2026-12-08T15:00:00Z |  | FR-15-4 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 형식이 틀린 입력 (빈 칸 등) |  |
| 401 | `UNAUTHORIZED` | 이메일이 없거나 비밀번호가 틀림 | 두 경우 모두 같은 문구 '이메일 또는 비밀번호가 틀렸습니다' (FR-01-4). 이메일이 없을 때도 가짜 해시를 비교해 응답 시간으로 구분되지 않게 함. 인증 보안 꼭 읽기 비밀번호가 없는 계정(2순위 소셜 로그인 회원, 결정 [42])도 같은 401 |
| 403 | `EMAIL_NOT_VERIFIED` | 비밀번호는 맞지만 이메일 인증을 마치지 않은 계정 | 로그인 쿠키를 발급하지 않음. 화면은 인증 메일 다시 보내기(3.22) 안내. 비밀번호가 틀리면 인증 여부와 관계없이 401이라, 비밀번호를 모르는 사람은 인증 상태를 알 수 없음 (FR-01-12). 인증 보안 꼭 읽기 |
| 429 | `RATE_LIMITED` | 분당 요청 한도 초과 (비밀번호 대입 공격을 늦춤) | next_action = WAIT |

### 3.3 로그인 연장: `POST /auth/refresh`

refresh 쿠키로 새 access 토큰을 받는다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-01(5번), 결정 [20], [35]
- 설계 메모: refresh 쿠키의 Path를 /api/v1/auth로 둠 (결정 [35] 변경, 👤 2026-12-08). 상태를 바꾸므로 GET이 아니라 POST. 로그아웃한 토큰이면 401

**요청 본문**

- 본문 없음. refresh 쿠키만 씀

**응답 본문**

- 204. Set-Cookie로 새 access 쿠키 발급. refresh 토큰은 바꾸지 않음 (결정 [20]: 7일 뒤 다시 로그인). access 만료로 401을 받은 화면이 부르고, 성공하면 원래 요청을 한 번 다시 보냄

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 401 | `UNAUTHORIZED` | refresh 쿠키가 없거나, 만료·폐기됐거나, 기록에 없음, 또는 계정이 지워짐 | Set-Cookie로 access·refresh 쿠키를 지움 → 화면은 게스트 상태로 돌아감 (FR-01-5). 쿠키를 지우지 않으면 화면이 401을 계속 받음 |

### 3.4 로그아웃: `POST /auth/logout`

refresh 토큰을 폐기하고 로그인 쿠키를 지운다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-01(5번), 결정 [20]
- 설계 메모: 로그인하지 않은 상태로 불러도 204 (여러 번 불러도 결과가 같음). 게스트 ID 쿠키는 지우지 않음

**요청 본문**

- 본문 없음

**응답 본문**

- 204. refresh 토큰을 폐기(revoked_at 기록)하고 Set-Cookie로 access·refresh 쿠키를 지움. refresh 쿠키가 이 주소에도 오도록 Path=/api/v1/auth (결정 [35] 변경). 로그인하지 않은 상태여도 204. 게스트 ID는 그대로

### 3.5 회원 탈퇴: `POST /auth/withdraw`

비밀번호를 다시 확인하고 계정과 그 계정의 데이터를 바로 지운다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-01(6·7·8번), 결정 [36]
- 설계 메모: 비밀번호를 본문에 담아야 해서 DELETE /me 대신 POST (👤 2026-12-08). DELETE의 본문은 프록시·도구에 따라 버려질 수 있음. 인증 보안 꼭 읽기

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `password` | string | Y | 비밀번호 다시 확인 | s3cure!pass | 64자 이하 | 인증 보안 꼭 읽기 |

**응답 본문**

- 204. 계정, 대화·메시지·인용·피드백, refresh 토큰을 한 트랜잭션으로 지우고, 방문 기록의 계정 ID는 비움. Set-Cookie로 access·refresh 쿠키를 지움. FR-01-6, 결정 [36]. 지운 뒤 남은 access 토큰은 계정이 없어 401 (FR-01-8)

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 비밀번호 칸이 비어 있음 |  |
| 401 | `UNAUTHORIZED` | 로그인하지 않았거나 비밀번호가 틀림 | 틀리면 아무것도 지우지 않음 (FR-01-7) |
| 429 | `RATE_LIMITED` | 분당 요청 한도 초과 | 남의 PC에서 비밀번호 대입 방지 |

### 3.6 내 상태: `GET /me`

로그인 여부, 등급, 오늘 남은 질문 수를 알려 준다. 화면이 처음 열릴 때 부르며 방문을 기록한다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-15, FR-17(1~4번), FR-12(6번), FR-02(3번)
- 설계 메모: GET인데 방문을 기록함: 사용자가 요청한 변경이 아닌 기록(로그·통계)이라 HTTP 규약상 안전한 메서드로 봄 (RFC 9110, 👤 2026-12-08). 게스트 ID가 없으면 이때 발급. 사진 남은 횟수는 2순위에 추가

**요청 본문**

- 본문 없음. 쿠키로 사용자를 정함

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `is_member` | boolean | Y | 로그인한 회원인가 | true |  | 200. 게스트 ID 쿠키가 없거나 지워진 게스트면 새로 발급 (FR-17-4). 오늘 첫 호출이면 방문 기록 한 줄 (FR-17-1) |
| `email` | string | N | 회원 이메일. 게스트는 null | kim@example.com |  | accounts.email |
| `role` | string | N | 권한. 게스트는 null | USER | USER, ADMIN (계정 권한) | accounts.role. 운영자 메뉴 표시 (2순위) |
| `tier` | string | Y | 이용 등급 | FREE | GUEST, FREE, PAID | 계산값: 비로그인 GUEST, paid_until이 지금보다 뒤면 PAID, 아니면 FREE |
| `paid_until` | datetime | N | 유료 만료 일시. 유료가 아니면 null |  |  | accounts.paid_until (2순위 결제로 채워짐) |
| `question_limit` | integer | Y | 오늘 질문 한도 | 5 | 게스트 5 / 무료 5 / 유료 100 (설정값) | FR-15-6 |
| `questions_left` | integer | Y | 오늘 남은 질문 수 (재해 분류 포함) | 3 | 0 이상 | FR-15-5. 서버 메모리에서 셈 (시스템 설계 4.3) |
| `resets_at` | datetime | Y | 한도가 다시 차는 시각 (다음 한국 자정) | 2026-12-08T15:00:00Z |  | FR-15-4 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 게스트 ID가 UUID 형식이 아님 | FR-02-4. 쿠키를 직접 고친 경우에만 생김 |
| 401 | `UNAUTHORIZED` | access 쿠키가 있는데 만료·위조됐거나 계정이 지워짐 | 게스트로 내려보내지 않고 401: 화면이 로그인 연장을 먼저 시도하게 함 |

### 3.7 챗봇 질문: `POST /chat`

질문을 받아 답변을 조각씩 보낸다. 회원이면 대화에 저장한다

- 이용 대상: 모두 · 이용 한도: 질문 1번 · 응답: SSE
- 관련 요구사항: FR-02(1·2번), FR-03(1~5번), FR-04(1~4번), FR-05(2번), FR-07(1~4번), FR-08(5번), FR-10(3번), FR-15
- 설계 메모: 회원은 conversation_id로 이어서 질문, 게스트는 앞 대화를 본문에 담아 보냄 (결정 [34]). 사고 대응·통계 의도도 이 API 안에서 처리 (프로세스 플로우 1번)

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `question` | string | Y | 질문 | 건설업 떨어짐 사례 알려줘 | 1,000자 이하, 공백만은 안 됨 | 로그에 내용 남기지 않음. 회원이면 messages.content (kind=QUESTION) |
| `conversation_id` | uuid | N | 이어서 물을 대화. 회원만. 비우면 새 대화 | 9b2f6c1e-… |  | conversations.id. 앞 대화의 조건을 DB에서 읽음 (FR-05-2) |
| `history[]` | array | N | 게스트의 앞 대화 (화면이 들고 있던 것) |  | 최근 6개 메시지까지 | 결정 [34]. 화면이 보낸 값이라 위조될 수 있음 → 조건(업종·재해 유형) 이어받기에만 쓰고 근거로 믿지 않음 (👤 2026-12-08) |
| `history[].kind` | string | Y | 질문인지 답변인지 | QUESTION | QUESTION, ANSWER (메시지 종류) |  |
| `history[].content` | string | Y | 글 내용 | 건설업 떨어짐 사례 알려줘 | 1,000자 이하 |  |

**응답 (SSE 이벤트: 칸 이름의 앞부분이 이벤트 이름)**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| (스트림) |  |  | 200, Content-Type: text/event-stream. 이벤트 순서: [notice] → token × N → citations → done. 도중 실패면 [notice] → token × k → error |  | 이벤트 하나 = event: 이름 + data: JSON 한 줄 | SSE (결정 [23]). EventSource는 GET만 되고 본문을 못 보내서, 화면은 fetch의 스트림으로 읽음. 질문은 상태를 바꾸는 요청이라 GET으로 만들지 않음 (결정 [35]). Cache-Control: no-cache, Caddy가 모아 두지 않고 바로 흘려보내게 설정 (첫 글자 3초) (👤 2026-12-08) |
| `notice.kind` | string | Y | 고정 안내의 종류 | INCIDENT | INCIDENT(사고 대응), LEGAL(법 위반 판단 질문) | 의도가 둘 중 하나일 때만, 답변 조각보다 먼저 한 번. LLM이 쓰지 않는 고정 문구 (👤 2026-12-08). 답변과 함께 messages.notice_kind에 저장해 대화를 다시 열 때도 보임 (결정 [38]) |
| `notice.incident` | object | N | 사고 대응 절차. INCIDENT가 아니면 null |  |  | GET /incident 응답과 같은 모양 (notice, steps[], reviewed_date, disclaimer). FR-07-1~4, 결정 [29] |
| `notice.message` | string | N | 법 위반 질문 안내. LEGAL이 아니면 null | 위반 여부는 판단하지 않습니다. 노무사·변호사 상담 또는 고용노동부 고객상담센터(1350)를 이용해 주세요 |  | FR-03-5. 관련 조문은 이어지는 답변과 인용으로 보여 줌 (👤 2026-12-08) |
| `token.text` | string | Y | 답변 조각 | 건설업 |  | OpenAI가 보내는 대로 바로 넘김 (FR-04-1). 날 글자가 아니라 JSON으로 감쌈: SSE는 줄바꿈이 구분자라 답변의 줄바꿈이 잘리기 때문 (👤 2026-12-08). 근거 없음·범위 밖 질문은 정해진 문장을 한 번에 보냄 (LLM 안 부름) |
| `citations.items[]` | array | Y | 출처 목록과 확인 결과 |  |  | 인용이 없어도 빈 목록으로 항상 보냄 → 화면 코드가 한 가지 (👤 2026-12-08). 모양은 대화 열기의 messages[].citations[]와 같음 (position, evidence_kind, evidence_id, verified, label). FR-04-2 |
| `done.content` | string | Y | 최종 답변 전문 | 건설업 떨어짐 사례는 … |  | 확인되지 않은 번호를 '(확인되지 않은 근거)'로 바꾼 최종본. 화면은 흘려 보낸 글자를 이 값으로 바꿔 끼움 → 화면 = 저장본 (FR-03-4) (👤 2026-12-08) 길이 상한에 걸렸으면 마지막으로 끝난 문장까지만 담음 (결정 [40]) |
| `done.message_id` | uuid | N | 저장된 답변 ID. 게스트는 null | 9b2f6c1e-… |  | messages.id. 화면이 이 값으로 피드백을 남김 (FR-13) |
| `done.conversation_id` | uuid | N | 대화 ID. 게스트는 null | 9b2f6c1e-… |  | 새 대화였으면 이때 만든 ID. 화면이 다음 질문에 담아 보냄 |
| `done.title` | string | N | 대화 제목. 게스트는 null | 건설업 떨어짐 사례 알려줘 |  | 새 대화면 대화 목록에 바로 추가할 때 씀 |
| `done.no_evidence` | boolean | Y | 근거를 찾지 못한 답변인가 | false |  | messages.no_evidence. 관리자 통계 (FR-14) |
| `done.truncated` | boolean | Y | 길이 상한에 걸려 잘린 답변인가 | false |  | messages.truncated. true면 화면이 답변 아래에 '답변이 길어 여기까지만 보여 드려요' 안내 (FR-04-4, 결정 [40]). 상한은 게스트·무료 1,500 / 유료 3,000 출력 토큰 (설정값). 인용 확인과 citations는 남긴 부분만 |
| `done.questions_left` | integer | Y | 오늘 남은 질문 수 | 2 |  | FR-15-5 |
| `error.code` | string | Y | 오류 코드 | UPSTREAM_UNAVAILABLE | UPSTREAM_UNAVAILABLE(OpenAI 실패, 첫 조각 15초 초과), INTERNAL_ERROR | 스트림이 시작된 뒤의 오류. 이 뒤에 done은 오지 않음. 첫 조각을 보낸 뒤에는 다시 시도하지 않음 (시스템 설계 4.6) |
| `error.message` | string | Y | 사용자에게 보일 안내 | 답변이 중단되었습니다. |  | 이미 나온 글자는 화면에 남김 (FR-04-3). 질문·답변 모두 저장하지 않음: 회원의 질문과 답변은 done 직전에 함께 저장 (👤 2026-12-08). 서버 쪽 실패라 한도에서 되돌림, 사용자가 연결을 끊은 경우는 되돌리지 않음 (👤 2026-12-08). notice를 받은 뒤 error가 오면 화면은 절차를 남기고 '비슷한 사례를 불러오지 못했습니다'로 안내 (프로세스 플로우 2번, 👤 2026-12-08) |
| `error.request_id` | string | Y | 요청 추적 ID | req_7f3a… |  | 공통 오류 형식과 같음 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 질문이 비었거나 길이 초과, 회원이 history를 보냄, history 형식이 틀림 | 스트림 시작 전, LLM 부르기 전. 한도에 세지 않음 |
| 401 | `UNAUTHORIZED` | 게스트가 conversation_id를 보냄, access 쿠키 만료·위조 | 대화는 회원만 (FR-02-5) |
| 404 | `NOT_FOUND` | 없는 대화이거나 다른 회원의 대화 | FR-05-5. 보안 꼭 읽기 |
| 429 | `RATE_LIMITED` | 오늘 질문 한도, 분당·서비스 전체 한도 초과 | LLM을 부르기 전 (FR-15-1~3). error.tier, error.next_limit, error.next_action (공통 규칙) |

### 3.8 대화 목록: `GET /conversations`

내 대화를 최근 순으로 보여 준다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-05(1·4번), FR-02(5번)
- 설계 메모: 페이지 번호로 나눔 (공통 규칙)

**쿼리**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `page` | integer | N | 쪽 번호 | 1 | 1 이상, 기본 1 | 공통 규칙 |
| `size` | integer | N | 한 쪽의 개수 | 20 | 1~100, 기본 20 | 공통 규칙 |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `items[].id` | uuid | Y | 대화 ID | 9b2f6c1e-… |  | conversations.id |
| `items[].title` | string | Y | 대화 제목 (첫 질문의 앞부분) | 건설업 떨어짐 사례 알려줘 | 40자 이하 | conversations.title. LLM으로 만들지 않음 |
| `items[].created_at` | datetime | Y | 대화를 시작한 일시 | 2026-12-08T03:00:00Z |  | conversations.created_at |
| `items[].last_used_at` | datetime | Y | 마지막으로 질문한 일시 | 2026-12-08T03:10:00Z |  | conversations.last_used_at. 이 값의 최근 순으로 정렬 (FR-05-1) |
| `total` | integer | Y | 내 대화 전체 개수 | 7 |  | 0이면 화면이 '아직 대화가 없습니다' (FR-05-4) |
| `page` | integer | Y | 지금 쪽 번호 | 1 |  |  |
| `size` | integer | Y | 한 쪽의 개수 | 20 |  |  |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | page·size가 범위를 벗어남 |  |
| 401 | `UNAUTHORIZED` | 게스트이거나 로그인이 만료됨 | FR-02-5 |

### 3.9 대화 열기: `GET /conversations/{conversation_id}`

대화 하나의 질문·답변과 인용, 내가 남긴 피드백을 보여 준다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-05(2·5번), FR-13(1번), FR-08(1·2번)
- 설계 메모: 남의 대화면 404 (FR-05-5)

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `conversation_id` | uuid | Y | 열 대화 | 9b2f6c1e-… |  | conversations.id |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `id` | uuid | Y | 대화 ID | 9b2f6c1e-… |  |  |
| `title` | string | Y | 대화 제목 | 건설업 떨어짐 사례 알려줘 |  |  |
| `created_at` | datetime | Y | 대화를 시작한 일시 | 2026-12-08T03:00:00Z |  |  |
| `messages[].id` | uuid | Y | 메시지 ID | 9b2f6c1e-… |  | messages.id. 오래된 순. 한 대화의 메시지는 나누지 않고 모두 줌 |
| `messages[].kind` | string | Y | 질문인지 답변인지 | ANSWER | QUESTION, ANSWER (메시지 종류) | messages.kind |
| `messages[].content` | string | Y | 글 내용 | 건설업 떨어짐 사례는 … |  | messages.content. 화면은 마크다운이 아닌 글자로 표시 (XSS 방지) |
| `messages[].created_at` | datetime | Y | 보낸 일시 | 2026-12-08T03:00:05Z |  |  |
| `messages[].no_evidence` | boolean | N | 근거를 찾지 못한 답변인가. 질문은 null | false |  | messages.no_evidence |
| `messages[].truncated` | boolean | N | 길이 상한에 걸려 잘린 답변인가. 질문은 null | false |  | messages.truncated (결정 [40]). 대화를 다시 열어도 안내가 보임 |
| `messages[].notice` | object | N | 답변 위에 보였던 고정 안내. 없거나 질문이면 null |  |  | 챗봇 질문의 notice 이벤트와 같은 모양 (kind, incident, message). messages.notice_kind만 저장하고, 절차·문구는 서버가 고정 문서에서 채움 → 문서가 고쳐지면 최신 절차가 보임 (검토일 표시). FR-07-1, FR-03-5, 결정 [38] (👤 2026-12-09) |
| `messages[].citations[].position` | integer | Y | 답변 안의 인용 순서 | 1 | 1부터 | citations.position. 질문이면 citations는 빈 목록 |
| `messages[].citations[].evidence_kind` | string | Y | 근거 종류 | CASE | CASE, GUIDE_CHUNK, LAW (근거 종류) | citations.evidence_kind. 화면이 이 값으로 원문 API를 고름 (사례 상세 / 지침 조각 원문 / 조문 원문) |
| `messages[].citations[].evidence_id` | string | Y | 근거 번호 | E001 |  | citations.evidence_id |
| `messages[].citations[].verified` | boolean | Y | 검색 결과에 있던 근거인가 | true |  | citations.verified. false면 화면에 '(확인되지 않은 근거)', 누를 수 없음 (FR-03-4) |
| `messages[].citations[].label` | string | N | 인용에 보일 이름 | E001 건설업 떨어짐 |  | 서버가 근거 테이블에서 채움 (사례: 번호·업종·유형 / 지침: 번호·이름 / 조문: 법령명·표기). 확인되지 않은 근거는 null. 챗봇 질문의 citations 이벤트와 같은 모양 |
| `messages[].feedback` | object | N | 내가 남긴 피드백. 없거나 질문이면 null |  |  | FR-13-1: 누른 버튼을 선택된 상태로 보여 줌 |
| `messages[].feedback.rating` | string | Y | 평가 | LIKE | LIKE, DISLIKE | feedbacks.rating |
| `messages[].feedback.reason_kind` | string | N | 싫어요 이유 |  | WRONG_SOURCE, IRRELEVANT, OTHER | feedbacks.reason_kind |
| `messages[].feedback.reason_text` | string | N | 직접 적은 이유 |  |  | feedbacks.reason_text |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | conversation_id가 UUID 형식이 아님 |  |
| 401 | `UNAUTHORIZED` | 게스트이거나 로그인이 만료됨 | FR-02-5 |
| 404 | `NOT_FOUND` | 없는 대화이거나 다른 회원의 대화 | 있는지조차 알려 주지 않으려고 둘 다 404 (FR-05-5). 보안 꼭 읽기 |

### 3.10 대화 지우기: `DELETE /conversations/{conversation_id}`

대화 하나와 그 답변·인용·피드백을 지운다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-05(3번), NFR(대화 기록 보관 기간)
- 설계 메모: 본문 없이 204 (공통 규칙)

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `conversation_id` | uuid | Y | 지울 대화 | 9b2f6c1e-… |  |  |

**응답 본문**

- 204. 대화와 그 메시지·인용·피드백을 지움. ON DELETE CASCADE (ERD). 다시 열면 404 (FR-05-3)

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | conversation_id가 UUID 형식이 아님 |  |
| 401 | `UNAUTHORIZED` | 게스트이거나 로그인이 만료됨 |  |
| 404 | `NOT_FOUND` | 없는 대화이거나 다른 회원의 대화 (이미 지운 대화 포함) |  |

### 3.11 피드백 남기기: `PUT /messages/{message_id}/feedback`

답변 하나에 좋아요·싫어요와 이유를 남기거나 고친다

- 이용 대상: 회원 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-13(1~6번)
- 설계 메모: 예시 행과 같음

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `message_id` | uuid | Y | 평가할 답변 | 9b2f6c1e-… |  | messages.id. 질문 메시지면 404 |

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `rating` | string | Y | 좋아요인지 싫어요인지 | DISLIKE | LIKE, DISLIKE (피드백 평가) | feedbacks.rating |
| `reason_kind` | string | N | 싫어요 이유 | WRONG_SOURCE | WRONG_SOURCE, IRRELEVANT, OTHER (피드백 이유) | LIKE면 이유 두 칸은 비워 저장. feedbacks.reason_kind |
| `reason_text` | string | N | 직접 적은 이유 | 인용한 조문이 질문과 달라요 | 500자 이하 | 로그에 남기지 않음. feedbacks.reason_text |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `rating` | string | Y | 저장된 평가 | DISLIKE |  | 200. 화면이 누른 버튼을 선택 상태로 (FR-13-1) |
| `reason_kind` | string | N | 저장된 이유 | WRONG_SOURCE |  |  |
| `reason_text` | string | N | 저장된 직접 적은 이유 | 인용한 조문이 질문과 달라요 |  |  |
| `updated_at` | datetime | Y | 마지막으로 고친 일시 | 2026-12-08T03:00:00Z |  | 다시 보내면 덮어씀 (FR-13-3) |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 이유 500자 초과, 허용되지 않은 값 | FR-13-5 |
| 401 | `UNAUTHORIZED` | 게스트이거나 로그인이 만료됨 | 화면은 버튼 대신 가입 안내 (FR-13-6) |
| 404 | `NOT_FOUND` | 없는 답변, 질문 메시지, 다른 회원의 답변 | FR-13-4 |

### 3.12 재해 분류: `POST /classify`

사고 설명을 재해 유형으로 분류하고 비슷한 사례를 함께 준다

- 이용 대상: 모두 · 이용 한도: 질문 1번 · 응답: JSON
- 관련 요구사항: FR-06(1~4번), FR-15
- 설계 메모: LLM을 써서 질문 한도에 1번으로 셈. 결과는 저장하지 않음 (프로세스 플로우 4번)

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `description` | string | Y | 사고 설명 | 프레스 금형을 교체하다 손이 끼였다 | 1,000자 이하, 공백만은 안 됨 | 저장하지 않음, 로그에 내용 남기지 않음 (개인정보, 프로세스 플로우 4번) |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `result` | string | Y | 분류 결과 종류 | CLASSIFIED | CLASSIFIED(분류됨), NOT_INCIDENT(사고 설명이 아님), NEED_MORE_INFO(정보 부족) | LLM 한 번으로 셋을 함께 판단 (프로세스 플로우 4번) |
| `accident_type` | string | N | 재해 유형. CLASSIFIED가 아니면 null | 끼임 | 떨어짐, 끼임, 깔림, 맞음, 부딪힘, 기타 (재해 유형) | FR-06-1. 화면이 이 값으로 사례 검색 필터를 미리 고름 (FR-06-2) |
| `guidance` | string | N | 다시 적어 달라는 안내. CLASSIFIED면 null | 어떤 작업 중에 어떻게 다쳤는지 더 적어 주세요 |  | FR-06-3·4 |
| `similar_cases[]` | array | Y | 판단에 참고한 비슷한 사례. CLASSIFIED가 아니면 빈 목록 |  | 최대 10건 | 모양은 사례 검색의 items[]와 같음 (id, industry, accident_type, cause_object, year, overview_preview) |
| `questions_left` | integer | Y | 오늘 남은 질문 수 | 2 |  | 분류도 질문 1번으로 셈. NOT_INCIDENT·NEED_MORE_INFO도 LLM을 불렀으므로 셈 (FR-15) |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 설명이 비었거나 1,000자 초과 | LLM을 부르기 전에 확인, 한도에 세지 않음 |
| 401 | `UNAUTHORIZED` | access 쿠키가 만료·위조됨 |  |
| 429 | `RATE_LIMITED` | 오늘 질문 한도, 분당·서비스 전체 한도 초과 | LLM을 부르기 전에 확인. error.tier, error.next_limit, error.next_action (공통 규칙) |
| 503 | `UPSTREAM_UNAVAILABLE` | OpenAI가 다시 시도한 뒤에도 실패 | 실패한 요청은 한도에서 되돌림 (사용자 잘못이 아니므로) |

### 3.13 사례 검색: `GET /cases`

업종·재해 유형으로 거른 사례 목록과 전체 건수를 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-09(1·2·4번), FR-06(2번)
- 설계 메모: 쿼리: industry, accident_type, page, size. 거를 수 있는 값 목록은 통계 API 응답으로 알 수 있음

**쿼리**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `industry` | string | N | 업종으로 거름 | 제조업 | 업종 코드값 10개 중 하나 | 목록에 없는 값이면 400 (오타를 0건으로 보이지 않게) |
| `accident_type` | string | N | 재해 유형으로 거름 | 끼임 | 재해 유형 코드값 6개 중 하나 |  |
| `page` | integer | N | 쪽 번호 | 1 | 1 이상, 기본 1 |  |
| `size` | integer | N | 한 쪽의 개수 | 20 | 1~100, 기본 20 | FR-09-2 |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `items[].id` | string | Y | 사례 번호 | E001 |  | cases.id. 공단 사례 E…, SIF 사례 S… |
| `items[].industry` | string | Y | 업종 | 건설업 |  | cases.industry |
| `items[].accident_type` | string | Y | 재해 유형 | 떨어짐 |  | cases.accident_type |
| `items[].cause_object` | string | Y | 기인물 | 비계 |  | cases.cause_object |
| `items[].year` | integer | N | 발생 연도 | 2021 |  | cases.year |
| `items[].overview_preview` | string | Y | 사고 개요 앞부분 | 신축공사 현장에서 재해자가 비계 해체 작업 중 … | 100자 + … | cases.overview를 잘라 줌. 목록이 무거워지지 않게 |
| `total` | integer | Y | 조건에 맞는 전체 건수 | 312 |  | FR-09-1. 0이면 화면이 '조건에 맞는 사례가 없습니다' (FR-09-4). 통계와 같은 코드로 셈 |
| `page` | integer | Y | 지금 쪽 번호 | 1 |  |  |
| `size` | integer | Y | 한 쪽의 개수 | 20 |  | 정렬: 연도 최신순, 연도가 없으면 뒤로, 같으면 사례 번호순 (쪽을 넘겨도 순서가 흔들리지 않게) |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 목록에 없는 업종·재해 유형, page·size 범위 밖 |  |

### 3.14 사례 상세: `GET /cases/{case_id}`

사례 하나의 경위·원인·대책을 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-09(3·5번), FR-03(1번)
- 설계 메모: 답변의 사례 인용을 눌렀을 때도 씀

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `case_id` | string | Y | 사례 번호 | E001 | 20자 이하 | cases.id |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `id` | string | Y | 사례 번호 | E001 |  | cases.id |
| `source` | string | Y | 출처 | 공단 재해사례 |  | cases.source (SIF, 공단 재해사례) |
| `industry` | string | Y | 업종 | 건설업 |  | cases.industry |
| `industry_detail` | string | N | 업종 세부 |  |  | cases.industry_detail |
| `accident_type` | string | Y | 재해 유형 | 떨어짐 |  | cases.accident_type |
| `related_type` | string | Y | 연관 유형 | 떨어짐 |  | cases.related_type |
| `work_category` | string | N | 작업 분류 |  |  | cases.work_category |
| `work` | string | N | 작업 | 비계 해체 작업 |  | cases.work |
| `cause_object` | string | Y | 기인물 | 비계 |  | cases.cause_object |
| `overview` | string | Y | 사고 개요 (경위) | 신축공사 현장에서 … |  | cases.overview |
| `cause` | string | Y | 재해 유발 요인 (원인) | 비계 해체 작업 중 … |  | cases.cause |
| `prevention` | string | Y | 예방 대책 | 비계 해체작업은 … |  | cases.prevention |
| `sido` | string | N | 시도 |  |  | cases.sido |
| `sigungu` | string | N | 시군구 |  |  | cases.sigungu |
| `year` | integer | N | 발생 연도 | 2021 |  | cases.year. 임베딩·라벨 출처는 내부 값이라 주지 않음. 표시 항목은 화면 설계에서 확정 (FR-09-3) |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 404 | `NOT_FOUND` | 없는 사례 번호 | 다른 사례를 대신 보여 주지 않음 (FR-09-5) |

### 3.15 통계: `GET /stats`

업종별·재해 유형별 사례 건수와 데이터 기준일을 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-10(1·2·4·5번)
- 설계 메모: 쿼리: industry (고르면 그 업종 안의 재해 유형별 건수). 사례 검색과 같은 코드로 셈 (stats_service)

**쿼리**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `industry` | string | N | 고르면 그 업종 안의 재해 유형별 건수 | 제조업 | 업종 코드값 10개 중 하나 | FR-10-2 |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `data_as_of` | date | Y | 데이터 기준일 | 2026-11-20 |  | 설정값 (ERD: 데이터 기준일은 설정). FR-10-4 |
| `industry` | string | N | 고른 업종. 안 골랐으면 null | 제조업 |  |  |
| `total` | integer | Y | 고른 조건 안의 전체 사례 수 | 1830 |  | by_accident_type 합과 같음 |
| `by_industry[].industry` | string | Y | 업종 | 건설업 | 업종 코드값 10개 모두 | 고른 업종과 상관없이 항상 전체 업종을 줌 (업종 그래프와 필터 목록에 씀) |
| `by_industry[].count` | integer | Y | 그 업종의 사례 수 | 3120 | 0 이상 |  |
| `by_accident_type[].accident_type` | string | Y | 재해 유형 | 끼임 | 재해 유형 6개 모두 | 0건인 유형도 빼지 않음 (그래프가 깨지지 않게, FR-10-5) |
| `by_accident_type[].count` | integer | Y | 그 유형의 사례 수 (고른 업종 안에서) | 412 | 0 이상 | 사례 검색에서 같은 조건으로 찾은 total과 같음 (FR-10-2). stats_service 하나로 셈 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 목록에 없는 업종 |  |

### 3.16 지침 정보: `GET /guides/{guide_id}`

지침 하나의 이름, 공표일, PDF 링크, 폐지 여부와 대체 지침을 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-08(4·6번), 결정 [30]
- 설계 메모: 폐지된 지침이면 폐지일과 대체 지침을 함께

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `guide_id` | string | Y | 지침 번호 | A-G-1-2025 | 30자 이하 | guides.id |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `id` | string | Y | 지침 번호 | A-G-1-2025 |  | 200. 폐지된 지침도 404가 아니라 정보를 줌 (FR-08-6) |
| `name` | string | Y | 지침 이름 | 추락방호망 설치 기술지침 |  | guides.name |
| `bundle` | string | Y | 묶음 | ④안전 | ①측정분석, ②독성시험, ③보건의학, ④안전 | guides.bundle |
| `published_date` | date | Y | 공표일 | 2025-03-10 |  | guides.published_date |
| `pdf_url` | string | Y | PDF 원문 링크 | https://portal.kosha.or.kr/… |  | guides.pdf_url. 화면은 새 탭으로 엶 |
| `is_abolished` | boolean | Y | 폐지됐는가 | false |  | guides.is_abolished. true면 '폐지된 지침입니다' (FR-08-6) |
| `abolished_date` | date | N | 폐지일. 폐지되지 않았으면 null |  |  | guides.abolished_date |
| `replaced_by` | object | N | 대체 지침. 없으면 null |  |  | guides.replaced_by |
| `replaced_by.id` | string | Y | 대체 지침 번호 | A-G-3-2026 |  |  |
| `replaced_by.name` | string | Y | 대체 지침 이름 | … |  | 자기 참조 관계를 한 번 더 읽음 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 404 | `NOT_FOUND` | 없는 지침 번호 | '근거를 찾을 수 없습니다' (FR-08-4) |

### 3.17 지침 조각 원문: `GET /guide-chunks/{chunk_id}`

인용한 조각의 원문과 지침 정보, 그 조각의 그림 목록을 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-08(1·3·4번), 결정 [26]
- 설계 메모: 인용의 evidence_id가 조각 ID라 조각 ID 하나로 찾음 (👤 2026-12-08). 조각 ID의 #은 주소에서 %23 (공통 규칙)

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `chunk_id` | string | Y | 조각 ID | A-G-1-2025#004 | #은 %23으로 인코딩 | guide_chunks.id. 인용의 evidence_id |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `id` | string | Y | 조각 ID | A-G-1-2025#004 |  |  |
| `section` | string | Y | 조각의 위치 (목차) | 4. 추락방호망의 구조 |  | guide_chunks.section |
| `content` | string | Y | 조각 원문 | 추락방호망은 … |  | guide_chunks.content (FR-08-1) |
| `start_page` | integer | Y | 시작 쪽 | 6 |  | guide_chunks.start_page. PDF에서 찾아보기용 |
| `guide.id` | string | Y | 지침 번호 | A-G-1-2025 |  | 지침 정보 API와 같은 모양. 폐지된 지침의 조각도 줌 (FR-08-6) |
| `guide.name` | string | Y | 지침 이름 | 추락방호망 설치 기술지침 |  | guides.name |
| `guide.bundle` | string | Y | 묶음 | ④안전 | ①측정분석, ②독성시험, ③보건의학, ④안전 | guides.bundle |
| `guide.published_date` | date | Y | 공표일 | 2025-03-10 |  | guides.published_date |
| `guide.pdf_url` | string | Y | PDF 원문 링크 | https://portal.kosha.or.kr/… |  | guides.pdf_url. 화면은 새 탭으로 엶 |
| `guide.is_abolished` | boolean | Y | 폐지됐는가 | false |  | guides.is_abolished. true면 '폐지된 지침입니다' (FR-08-6) |
| `guide.abolished_date` | date | N | 폐지일. 폐지되지 않았으면 null |  |  | guides.abolished_date |
| `guide.replaced_by` | object | N | 대체 지침. 없으면 null |  |  | guides.replaced_by |
| `guide.replaced_by.id` | string | Y | 대체 지침 번호 | A-G-3-2026 |  |  |
| `guide.replaced_by.name` | string | Y | 대체 지침 이름 | … |  | 자기 참조 관계를 한 번 더 읽음 |
| `figures[].figure_no` | integer | Y | 그림 번호 | 1 |  | guide_chunk_figures → guide_figures. 그림이 없으면 빈 목록 |
| `figures[].title` | string | Y | 그림 제목 | 추락방호망의 구성(예시) |  | guide_figures.title |
| `figures[].page` | integer | Y | 그림이 있는 쪽 | 6 |  | guide_figures.page |
| `figures[].is_full_page` | boolean | Y | 쪽 전체 이미지인가 | false |  | guide_figures.crop_mode가 쪽전체면 true. 화면이 '그림을 잘라내지 못해 쪽 전체를 보여 줍니다' 안내 (FR-08-3) |
| `figures[].image_url` | string | Y | 그림 이미지 주소 | /api/v1/guides/A-G-1-2025/figures/1 |  | 지침 그림 API 주소. 화면이 주소를 직접 조립하지 않게 서버가 줌 |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 404 | `NOT_FOUND` | 없는 조각 ID | FR-08-4 |

### 3.18 지침 그림: `GET /guides/{guide_id}/figures/{figure_no}`

지침 그림 하나를 이미지로 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: 이미지
- 관련 요구사항: FR-08(1·3번), 결정 [26]
- 설계 메모: 좌표로 잘라 PNG로. 자르기에 실패한 그림은 쪽 전체 (FR-08-3)

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `guide_id` | string | Y | 지침 번호 | A-G-1-2025 |  | guide_figures.guide_id |
| `figure_no` | integer | Y | 그림 번호 | 1 | 1 이상 | guide_figures.figure_no |

**응답 본문**

- PNG 이미지. 200. 그림은 바뀌지 않으므로 Cache-Control로 하루 캐시. 미리 잘라 둘지 요청 때 자를지는 구현 때 정함 (자르기에 PDF 원본이 필요)

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | figure_no가 숫자가 아님 |  |
| 404 | `NOT_FOUND` | 없는 지침이거나 없는 그림 번호 | 오류는 이미지가 아닌 JSON으로 줌 (공통 오류 형식) |

### 3.19 조문 원문: `GET /laws/{law_chunk_id}`

인용한 조문의 법령 이름, 조 번호, 원문, 시행일을 준다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-08(2·4번), 결정 [27], [28]
- 설계 메모: ID에 한글이 있어(기준규칙-제42조) 주소에서는 URL 인코딩됨

**경로 값**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `law_chunk_id` | string | Y | 조문 조각 ID | 기준규칙-제42조 | 한글은 URL 인코딩 | law_chunks.id. 인용의 evidence_id |

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `id` | string | Y | 조각 ID | 기준규칙-제42조 |  |  |
| `law_name` | string | Y | 법령 이름 | 산업안전보건기준에 관한 규칙 |  | law_chunks.law_name (FR-08-2) |
| `kind` | string | Y | 조문인지 별표인지 | 조문 | 조문, 별표 (조문 종류) | law_chunks.kind |
| `label` | string | Y | 조 번호 표기 | 제42조 |  | law_chunks.label (FR-08-2) |
| `part` | string | N | 부분 (조문이 길어 나눴을 때) |  |  | law_chunks.part |
| `title` | string | Y | 조 제목 | 추락의 방지 |  | law_chunks.title |
| `section` | string | Y | 편·장·절 위치 | 제2편 안전기준 > 제1장 … |  | law_chunks.section |
| `related_text` | string | N | 관련 조문 |  |  | law_chunks.related_text |
| `content` | string | Y | 조문 원문 | 제42조(추락의 방지) ① 사업주는 … |  | law_chunks.content (FR-08-2) |
| `effective_date` | date | Y | 시행일 | 2025-06-01 |  | law_chunks.effective_date. 법이 바뀌었는지 알 수 있게 표시 (FR-08-2) |
| `original_url` | string | N | 국가법령정보센터 원문 링크 |  |  | law_chunks.original_url |

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 404 | `NOT_FOUND` | 없는 조문 ID | '근거를 찾을 수 없습니다' (FR-08-4) |

### 3.20 사고 대응 절차: `GET /incident`

119 고지와 사람이 검토한 대응 절차를 준다 (LLM 없음)

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: JSON
- 관련 요구사항: FR-07(2·3·5번), 결정 [29]
- 설계 메모: OpenAI·DB가 멈춰도 동작 (고정 문서). '사고가 났어요' 버튼

**요청 본문**

- 본문 없음. DB와 OpenAI를 읽지 않고 content/의 고정 문서만 읽음 → 둘이 멈춰도 동작 (FR-07-5)

**응답 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `notice` | string | Y | 맨 위 고지 | 먼저 119에 신고하세요 |  | FR-07-1 |
| `steps[].order` | integer | Y | 단계 순서 | 1 | 1부터 | 문서 순서 그대로 (FR-07-3) |
| `steps[].title` | string | Y | 단계 이름 | 작업 중지와 대피 |  | 사람이 검토한 문서 글자 그대로. LLM이 바꾸지 않음 (결정 [29]) |
| `steps[].content` | string | Y | 단계 설명 | 추가 사고 위험이 있으면 즉시 작업을 멈추고 … |  |  |
| `steps[].law_refs[].id` | string | Y | 근거 조문 ID. 법적 의무가 없는 단계면 law_refs는 빈 목록 | 산안법-제54조 |  | 누르면 조문 원문 API (FR-07-2). 조문 수집 때 원문 확인 (결정 [29]) |
| `steps[].law_refs[].label` | string | Y | 근거 조문 표기 | 산업안전보건법 제54조 |  | DB를 읽지 않으려고 표기도 고정 문서에 함께 적음 |
| `reviewed_date` | date | Y | 문서를 사람이 마지막으로 검토한 날 | 2026-12-08 |  | 언제 기준의 절차인지 보여 줌 |
| `disclaimer` | string | Y | 면책 문구 | 이 안내는 일반 절차이며 … |  | 프로세스 플로우 2번 |

### 3.21 이메일 인증 확인: `POST /auth/verify-email`

메일의 링크에 담긴 토큰으로 계정의 이메일을 인증한다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-01(11·13번), 결정 [41]
- 설계 메모: 메일의 링크는 화면 주소(/verify-email?token=…)로 열리고, 화면이 이 API를 부름 (👤 2027-01-01). 링크를 서버가 GET으로 바로 처리하지 않는 이유: 메일 보안 검사가 링크를 미리 열어 보기만 해도 인증이 끝날 수 있고, 상태를 바꾸는 요청은 GET으로 만들지 않음 (결정 [35]). 인증해도 로그인되지는 않음. 인증 보안 꼭 읽기

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `token` | string | Y | 메일 링크에 담긴 토큰 | k3JhQ… | 43자 (무작위 32바이트를 주소에 쓸 수 있는 글자로) | DB에는 SHA-256 해시만 저장 (email_verifications.token_hash). 로그에 남기지 않음. 인증 보안 꼭 읽기 |

**응답 본문**

- 204. 계정에 인증 일시(accounts.email_verified_at), 토큰에 쓴 일시(used_at)를 기록. 로그인 쿠키를 발급하지 않음 → 화면은 '인증이 끝났어요' 안내 뒤 로그인 화면으로. 이미 쓴 토큰이고 계정이 인증돼 있으면 그대로 204 (링크를 두 번 눌러도 오류가 아님)

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 토큰 칸이 비었거나 형식이 틀림 |  |
| 400 | `VERIFICATION_INVALID` | 없는 토큰이거나 24시간이 지남 | 둘 중 어느 쪽인지 알려 주지 않음. 화면은 이메일을 적어 인증 메일 다시 보내기(3.22). FR-01-13 |
| 429 | `RATE_LIMITED` | 분당 요청 한도 초과 | 토큰을 마구 넣어 보는 것을 늦춤. next_action = WAIT |

### 3.22 인증 메일 다시 보내기: `POST /auth/resend-verification`

인증 전 계정에 인증 메일을 다시 보낸다

- 이용 대상: 모두 · 이용 한도: 세지 않음 · 응답: 없음 (204)
- 관련 요구사항: FR-01(12·13·15번), 결정 [41]
- 설계 메모: 계정이 없거나 이미 인증된 이메일이어도 같은 204: 이메일이 가입돼 있는지 알려 주지 않음 (👤 2027-01-01). 새 토큰을 만들면 앞 토큰은 지움 (마지막 메일의 링크만 유효)

**요청 본문**

| 칸 | 타입 | 필수 | 설명 | 예시 | 제약·허용값 | 비고 |
|---|---|---|---|---|---|---|
| `email` | string | Y | 가입할 때 쓴 이메일 | kim@example.com | 이메일 형식, 254자 이하 | 소문자로 바꿔 찾음 |

**응답 본문**

- 204. 인증 전 계정이면 새 토큰을 만들어 메일을 보냄. 그 밖에는 아무 일도 하지 않음. 발송이 실패해도 204이고 로그에만 남김 (응답으로 가입 여부가 드러나지 않게). 화면은 '메일이 오지 않으면 1분 뒤 다시 보내기' 안내

**오류**

| 상태 | 코드 | 언제 | 비고 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 이메일 형식이 틀림 |  |
| 429 | `RATE_LIMITED` | 분당 요청 한도 초과, 또는 같은 주소로 1분에 1통·하루 5통 초과 | 계정이 있든 없든 주소 기준으로 셈 (한도로도 가입 여부가 드러나지 않게). next_action = WAIT / TOMORROW. FR-01-15 |

## 4. 오류 코드

본문 모양은 1장의 오류 형식을 따른다. 스트리밍 중의 오류는 SSE `error` 이벤트에 같은 코드를 담는다.

| HTTP 상태 | 코드 | 언제 | 화면이 할 일 | 관련 요구사항 |
|---|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 형식이 틀린 입력, 목록 밖 조건 값, 형식이 틀린 게스트 ID | 어느 칸이 틀렸는지 안내 | PRD 6.2 |
| 400 | `VERIFICATION_INVALID` | 이메일 인증 링크의 토큰이 없거나 24시간이 지남 | '링크가 만료되었거나 올바르지 않아요' 안내와 인증 메일 다시 보내기 | FR-01-13 |
| 401 | `UNAUTHORIZED` | 로그인 필요(게스트가 대화 목록·피드백 요청), 토큰 만료·폐기, 로그인 실패, 탈퇴한 계정의 토큰 | 로그인·가입 안내. access 만료면 화면이 연장을 한 번 시도 | FR-01, FR-13-6 |
| 403 | `FORBIDDEN` | 권한 없음 (운영자 화면, 2순위) | 권한 없음 안내 | FR-14 |
| 403 | `EMAIL_NOT_VERIFIED` | 이메일 인증을 마치지 않은 계정으로 로그인 (비밀번호는 맞음) | '이메일 인증이 필요합니다' 안내와 인증 메일 다시 보내기 | FR-01-12 |
| 404 | `NOT_FOUND` | 없는 것, 또는 남의 것 (있는지조차 알려 주지 않음) | 찾을 수 없음 안내 | FR-05-5, FR-08, FR-09, FR-13-4 |
| 409 | `EMAIL_TAKEN` | 이미 가입된(인증을 마친) 이메일로 가입 요청 | 이메일 칸에 '이미 가입된 이메일' 안내와 로그인 링크 | FR-01 |
| 413 | `PAYLOAD_TOO_LARGE` | 업로드 크기 초과 (2순위) | 크기 상한 안내 | FR-11, FR-12 |
| 429 | `RATE_LIMITED` | 이용 한도 초과, 인증 메일 발송 한도 초과. Retry-After 헤더와 등급·다음 등급 안내 종류 | 게스트·유료·전체: 내일 다시 / 무료: 내일 다시 + 유료 안내 (요금제 화면이 생긴 뒤, 숫자는 error.next_limit) / 분당: 잠시 후 | FR-15, FR-12 |
| 500 | `INTERNAL_ERROR` | 예상하지 못한 오류. 내부 내용은 보이지 않고 request_id만 | 오류 안내와 request_id |  |
| 503 | `UPSTREAM_UNAVAILABLE` | OpenAI가 다시 시도 후에도 실패 (스트리밍이 아닌 요청), 인증 메일 발송 실패 | 잠시 후 다시 시도 안내 | PRD 7장 신뢰성 |
