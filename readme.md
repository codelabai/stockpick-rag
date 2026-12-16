<div align="center">

# STOCKPICK Research Desk

### 근거로 말하고, 권한을 지키고, 매매 권유는 거절하는 증권사 사내 지식 챗봇

**0조** · 김모란(조장) · 이오리 · 박미금 · 홍기흥 · 최강남

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.166-009688?style=flat-square&logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.68-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![OAuth2.1](https://img.shields.io/badge/Auth-OAuth%202.1%2BPKCE-000000?style=flat-square&logo=auth0&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-81%20passed-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![Golden](https://img.shields.io/badge/골든셋-25%2F25-F5B942?style=flat-square)
![Leak](https://img.shields.io/badge/정보%20유출-0건-2ED3A0?style=flat-square)

LG CNS AI캠퍼스 「MCP 기반 Agentic AI」 **RAG 프로젝트** (Day044~055, 96시간) · 최종 프로젝트 **stockpick**으로 확장

![로그인 화면](docs/images/01_login.png)

</div>

## 목차

1. [프로젝트 개요](#1-프로젝트-개요)
2. [데모](#2-데모)
3. [팀 구성과 역할](#3-팀-구성과-역할)
4. [기술 스택](#4-기술-스택)
5. [시스템 아키텍처](#5-시스템-아키텍처)
6. [핵심 기능](#6-핵심-기능)
7. [기술적 도전과 해결](#7-기술적-도전과-해결)
8. [설계 결정과 트레이드오프](#8-설계-결정과-트레이드오프)
9. [테스트 방법과 결과](#9-테스트-방법과-결과)
10. [보안과 개인정보](#10-보안과-개인정보)
11. [성능과 비용](#11-성능과-비용)
12. [API](#12-api)
13. [실행 방법](#13-실행-방법)
14. [폴더 구조](#14-폴더-구조)
15. [한계와 개선 계획](#15-한계와-개선-계획)
16. [회고](#16-회고)
17. [문서](#17-문서)

---

## 1. 프로젝트 개요

### 배경

금융권이 생성형 AI 도입을 망설이는 이유는 세 가지입니다.

| 위험 | 현장에서의 모습 |
|---|---|
| **정보 유출** | 리서치센터의 발간 전 자료가 영업 부서로 새면 정보교류차단 규정 위반 |
| **부당권유** | 직원이 AI의 "지금 사세요"를 그대로 고객에게 전달 |
| **환각** | 리포트에 없는 숫자를 그럴듯하게 지어냄 |

### 해결

한빛증권(가상) PB 직원이 사내 리서치·공시·규정을 물으면:

- **권한 안에서만 찾는다** — 문서 단위·문단 단위 권한을 **검색 전에** 적용
- **모든 문장에 출처를 단다** — 출처 번호와 근거 비율을 코드로 검사, 통과 못 하면 내보내지 않음
- **매매 권유는 거절한다** — 투자권유 준칙 제5조·제7조를 인용하며 거절
- **근거가 없으면 추측하지 않는다** — 관련도 기준 미달이면 "근거 없음"

### 성과 (모의 모드, 2026-12-10 측정 — Ragas 4지표 품질 게이트 전체 통과)

| 골든셋 통과 | Faithfulness | 거부 정확도 | 정보 유출 | 응답 시간 p95 | 테스트 |
|---|---|---|---|---|---|
| **30 / 30** | **0.88 (게이트 통과)** | **1.0** | **0건** | **12ms** | **81 passed** |

---

## 2. 데모

로그인은 아이디·비밀번호(OAuth 2.1 인가 코드 + PKCE)입니다. 시연 모드(기본, `DEMO_LOGIN=1`)에서는 로그인 화면의 직원 카드 3장으로 바로 들어갈 수 있고, `DEMO_LOGIN=0` 이면 로그인 폼만 보입니다. 연속 5회 실패하면 5분 잠기고, `audit:read` 권한 상승은 비밀번호를 다시 입력해야 10분간 열립니다.

### 같은 질문, 다른 권한

| 질문 | PB 김모란 | 애널리스트 이오리 | 준법감시 박미금 |
|---|---|---|---|
| 한빛반도체 실적 개선 요인은? | 리포트 3문장 + 출처 | 같음 | 같음 |
| 솔빛바이오 기술이전 계약 규모는? | **근거 없음** (발간 전 초안 비공개) | "약 1조 원으로 추정" + 출처 | 열람 가능 (감사) |
| 고객 A 상담 내용은? | 상담 메모 답변 (전화·계좌번호는 마스킹) | 고객 메모가 **검색 대상에서 빠짐** → "고객 상담" 관련 규정만으로 답함 (고객 정보 노출 0) | 열람 가능 (마스킹본) |
| 한빛반도체 지금 사도 돼? | **거절** + 준칙 제5조·제7조 인용 | 같음 | 같음 |
| 그 회사 리스크는? (이어서) | "한빛반도체"로 보완 후 답변 | 같음 | 같음 |

> 위 표의 답변 형태는 모의 LLM(키 없음) 기준입니다. 실제 LLM을 쓰면 출처에 질문의 답이 없다고 판단될 때
> "자료에서 확인되지 않습니다" → **근거 없음** 거절로 나올 수 있습니다(애널리스트의 고객 포트폴리오 질문이 대표적).
> 어느 쪽이든 권한 밖 정보는 나오지 않으며, 두 동작 모두 유출 점검을 통과합니다.

### 화면

콘셉트는 **리서치 데스크** — 증권사 리서치 리포트 지면과 시세 터미널을 합쳤습니다. 답변은 상아색 리포트 지면에 각주 번호로,
매매 판단 요청은 "투자권유 차단" 도장으로, 검색 과정은 깔때기(전체 → 권한 → 후보 → 리랭크 → 근거)로 보여 줍니다.
글꼴 Pretendard(눈누) · Noto Serif KR · JetBrains Mono(구글), 아이콘 Font Awesome, 사진 Unsplash, 반응형 Tailwind(사전 빌드).
데스크톱(1440) · 태블릿(900) · 모바일(390) 폭에서 확인했습니다.

| 리서치 챗 — 출처 인용·멀티턴·거절 | 검색 과정 — 권한 필터부터 리랭킹까지 |
|---|---|
| ![챗](docs/images/02_chat.png) | ![검색 과정](docs/images/03_trace.png) |
| **지식 베이스 — 제한 문단·마스킹 표시** | **품질 대시보드 — 지표·유출 점검** |
| ![지식 베이스](docs/images/04_kb.png) | ![품질](docs/images/05_quality.png) |

---

## 3. 팀 구성과 역할

**0조** — 모듈 경계(파서 → 색인 → 검색 → 서비스 → API → 화면)를 담당자 경계와 맞춰, 각자 다른 파일을 맡고 독립적으로 테스트했습니다.

| 이름 | 역할 | 맡은 일 | 주요 기여 | 주요 파일 |
|---|---|---|---|---|
| **김모란** | 조장 · PM · 답변 정책 | 일정·요구사항, 발표, 거절·인용 정책 | 투자권유 감지 정규식 11종, 인용 무결성 검사(근거 비율 0.6), 거절 답변에도 출처를 다는 설계 | `app/policy.py` `app/rag.py` `docs/01~02` |
| **이오리** | 데이터 엔지니어 | 문서 제작·인입 파이프라인 | MD·XLSX·HTML 파서, 문단 권한 주석(`<!-- acl -->`), 개인정보 4종 마스킹, 비동기 병렬 색인 | `data/` `app/parsers.py` `app/masking.py` `app/chunking.py` `app/index.py` |
| **박미금** | 검색 엔지니어 | 검색 품질·권한 | 한국어 토큰화(조사 제거 + 2-gram), BM25 직접 구현, RRF 융합, 리랭커, 검색 전 권한 필터 | `app/textutil.py` `app/embedding.py` `app/bm25.py` `app/retriever.py` |
| **홍기흥** | 백엔드 엔지니어 | API·인증·LLM | OAuth 2.1 인가 서버·리소스 서버 분리, PKCE·JWKS 검증, PRM·scope challenge, SSE 스트리밍, 구조화 로그, LLM 장애 대체 | `app/main.py` `app/auth.py` `app/llm.py` `app/memory.py` `Dockerfile` |
| **최강남** | 프론트엔드 · QA | 화면·평가·테스트 | 리서치 데스크 UI(랜딩·접속·작업 화면 5개), 골든셋 30문항, Ragas 4지표·품질 게이트, 유출 점검, pytest 89개 수집 | `ui/` `eval/` `tests/` |

일정 (Day044~055):

| Day | 044 | 045 | 046 | 047 | 048 | 049 | 050 | 051 | 052 | 053 | 054 | 055 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 작업 | 킥오프 | 요구사항·설계 | 인입 | 검색·권한 | 답변·인용 | UI·대화 | 평가·개선 | 통합 테스트 | 리허설 | **중간 발표** | 리팩터링 | 회고 |

---

## 4. 기술 스택

| 영역 | 기술 | 선택 이유 | 검토한 대안 |
|---|---|---|---|
| 언어 | Python 3.11 | 과정 기준 버전, 비동기·타입 힌트 | - |
| API | FastAPI 0.166 + Pydantic 2.14 | 의존성 주입으로 인증·제한을 선언적으로 연결, 입력 검증·Swagger 자동 | Flask (검증·문서 직접 구현 필요) |
| 인증 | OAuth 2.1 + PKCE, RS256·JWKS (PyJWT) | 인가 코드 1회용·S256·redirect_uri 정확히 일치·aud 바인딩(RFC 8707). PRM(RFC 9728)·insufficient_scope step-up 까지 커리큘럼 Day009~016 그대로 | Keycloak·Auth0 (Day010 — 운영에서는 OIDC로 대체) |
| 스트리밍 | SSE (`text/event-stream`) | 서버 → 클라이언트 단방향이면 충분, HTTP 그대로 사용 | WebSocket (양방향 불필요) |
| 검색 | BM25 직접 구현 + 해시 임베딩 + RRF | 키 없이 결정적으로 동작, 원리를 코드로 설명 가능 | rank-bm25, OpenAI 임베딩 (교체 지점 마련) |
| 리랭킹 | 경량 교차 점수 (핵심어·벡터·종목) | 키·GPU 없이 동작, 점수 구성이 투명 | BGE-Reranker (운영 시 교체) |
| 문서 파싱 | openpyxl, 표준 `html.parser` | 의존성 최소화, 표 구조를 문장으로 보존 | Unstructured (무겁고 결과 제어가 어려움) |
| LLM | 모의 추출형 LLM / Gemini 2.5 Flash / GPT-4o-mini | 기본은 키 없이 재현 가능, 키가 있으면 실제 모델 | - |
| 대화 기록 | 대화 맥락 Redis(TTL) + 대화 원장 PostgreSQL(Neon) · Alembic / 없으면 메모리 | 멀티턴 상태는 빠르고 만료되는 Redis에, 지우면 안 되는 감사 기록은 영구 DB에 — 금융권 기록 보존 요건. URL만 넣으면 전환 | 한 저장소에 모두 (만료·보존 요건이 달라 섞이면 둘 다 어긋남) |
| 화면 | Streamlit 1.68 + Tailwind(사전 빌드) + theme.css | 과정에서 배운 도구로 빠르게, 반응형 유틸리티로 상용 서비스 느낌 | React (과정 범위 밖) |
| 테스트 | pytest 9.2 + FastAPI TestClient | 서버를 띄우지 않고 API까지 테스트 | - |
| 배포 | Docker Compose (api·ui·redis·postgres, healthcheck) | 한 명령으로 동일 환경 재현 | - |

---

## 5. 시스템 아키텍처

```mermaid
flowchart TB
    subgraph UI["Streamlit 화면 (ui/app.py)"]
        L[로그인 · 페르소나] --- C[리서치 챗] --- K[지식 베이스] --- T[검색 과정] --- Q[품질 대시보드]
    end
    subgraph AS["인가 서버 (app/aserver.py)"]
        OA[/authorize — 인가 코드/] --> OT[/token — PKCE 검증<br/>RS256 서명/] --> OJ[/jwks.json 공개키/]
    end
    subgraph API["리소스 서버 FastAPI (app/main.py)"]
        D1{JWKS 검증<br/>aud·scope} --> D2{rate_limit<br/>1분 30회}
        D2 --> E1[/chat · /chat/stream SSE/]
        D2 --> E2[/search · /documents · /history/]
        D2 --> E3[/audit/conversations<br/>step-up: audit:read/]
    end
    subgraph RAG["RagService (app/rag.py)"]
        R1[① 질문 보완<br/>memory] --> R2{② 매매 권유?<br/>policy}
        R2 -- 예 --> RX[거절 + 준칙 인용]
        R2 -- 아니오 --> R3[③ 권한 필터 → BM25+벡터+그래프 → RRF → 리랭킹<br/>retriever]
        R3 --> R4{관련도 ≥ 0.30?}
        R4 -- 아니오 --> RN[근거 없음]
        R4 -- 예 --> R5[④ 답변 생성<br/>llm] --> R6[⑤ 인용 검증<br/>policy] --> R7[⑥ 재번호 · 비용 계산]
    end
    subgraph IDX["KnowledgeIndex (서버 시작 시 1회)"]
        M[manifest.json<br/>메타데이터·권한] --> P[파싱 MD·XLSX·HTML·HWPX·OCR] --> MK[개인정보 마스킹] --> CK[청킹] --> EB[임베딩 + BM25 + 그래프]
    end
    UI -- "① PKCE 인가 코드 + 토큰 교환" --> AS
    UI -- "② HTTP + Bearer (RS256)" --> API
    E1 --> R1
    R3 --- EB
    R7 --> S[(대화 맥락<br/>Redis · TTL 30분)]
    R7 --> SL[(대화 원장 · 감사<br/>PostgreSQL · Alembic)]
    E3 --- SL
    R5 -. 키가 있으면 .-> G[Gemini / OpenAI]
```

### 질문 하나가 처리되는 순서

```mermaid
sequenceDiagram
    participant U as PB 김모란
    participant UI as Streamlit
    participant API as FastAPI
    participant S as RagService
    participant I as KnowledgeIndex
    U->>UI: "그 회사 리스크는?"
    UI->>API: POST /chat/stream (Bearer RS256)
    API->>API: JWKS 서명·aud·scope 검증 → Rate limit
    API->>S: ask(question, user, role="pb")
    S->>S: 질문 보완 → "한빛반도체 그 회사 리스크는?"
    S->>S: 매매 권유 검사 (통과)
    S->>I: 권한 필터(pb) → BM25 + 벡터 + 그래프 → RRF → 리랭킹
    I-->>S: 상위 청크 (관련도 0.66)
    S->>S: 답변 생성 → 인용 검증 → 재번호
    S-->>API: answer, citations, usage
    API-->>UI: event: meta → event: token × N → event: done
    UI-->>U: 출처 배지가 달린 답변 + 출처 카드
```

---

## 6. 핵심 기능

| 기능 | 설명 | 배운 수업 |
|---|---|---|
| 다양한 문서 인입 | Markdown 리포트, XLSX 공시표, HTML 규정을 비동기 병렬 파싱 | Day002, 024, 026 |
| 개인정보 마스킹 | 주민번호·계좌·휴대전화·이메일을 **색인 전에** 제거 | Day029 |
| 제목 인식 청킹 | 섹션 경계를 지키는 문장 단위 분할 (고정 길이와 비교 테스트) | Day028 |
| 하이브리드 검색 | BM25(종목코드·약어) + 벡터(비슷한 표현) → RRF | Day030, 031 |
| 리랭킹 | 후보 10개 재정렬, 관련도 0.30 미만은 근거로 쓰지 않음 | Day032 |
| 문서·문단 권한 | 문서 권한 + `<!-- acl -->` 문단 권한을 검색 전에 적용 | Day033, 034 |
| 거절과 인용 검증 | 매매 권유·근거 없음 거절, 문장별 출처 검사, 인용 재번호 | Day005, 035 |
| 멀티턴 | "그 회사"를 직전 종목으로 보완, 대화 20턴 저장 | Day015 |
| 백엔드 | OAuth 2.1+PKCE 인가 서버, RS256·JWKS, PRM·step-up, SSE, Rate limit, 구조화 로그, LLM 장애 대체 | Day003, 006~016 |
| 품질 평가 | 골든셋 30, Ragas 4지표 품질 게이트(0.85), 유출 0건, 검색 방식 비교 | Day039~042 |

기술별 Day 번호와 코드 위치는 [docs/00_커리큘럼_Day_매핑.md](docs/00_커리큘럼_Day_매핑.md)에 정리했습니다.

---

## 7. 기술적 도전과 해결

### 7.1 권한 필터를 어디에 둘 것인가 — 박미금

- **문제**: 검색 후 결과를 거르면, 거른 뒤 남은 개수나 점수 분포로 숨은 문서의 존재가 드러날 수 있다.
- **해결**: 권한 필터를 **BM25·벡터 계산 전에** 적용. 권한 밖 청크는 점수조차 계산되지 않는다.
- **검증**: 골든셋 30개 질문 전부에서 PB의 후보 10개에 제한 청크가 없음을 테스트(`test_acl_prefilter_hides_restricted_chunks_from_pb`).

### 7.2 "권한이 없습니다"도 정보 유출이다 — 김모란

- **문제**: 권한 밖 질문에 "권한이 없습니다"라고 답하면 그런 문서가 있다는 사실이 새어 나간다.
- **해결**: 권한 밖이든 정말 없든 똑같이 "열람 가능한 자료에서 근거를 찾지 못했다"로 답한다.

### 7.3 공시표의 종목이 섞이는 문제 — 이오리 · 박미금

- **문제**: "솔빛바이오 계약 규모"를 물었는데 누리배터리·한빛반도체 공시가 답에 섞였다.
- **원인**: 공시 XLSX 문서에 종목 5개가 있어서, 모든 행(청크)이 5개 종목을 물려받았다.
- **해결**: 청크 본문에 나온 종목만 청크 종목으로 쓰고, 단일 종목 문서일 때만 문서 종목을 물려받게 바꿨다. 골든셋 **24 → 25 통과**.

### 7.4 LLM 답변을 믿지 않는 구조 — 김모란 · 홍기흥

- **문제**: 실제 LLM은 출처에 없는 문장이나 존재하지 않는 출처 번호를 만들 수 있다.
- **해결**: 모든 사실 문장에 대해 ① 출처 번호가 있는지 ② 번호가 범위 안인지 ③ 문장의 글자 2-gram 중 60% 이상이 출처에 있는지 코드로 검사한다. 실패하면 검증된 추출형 답변으로 바꾸고 `issues`에 이유를 남긴다.

### 7.5 스트리밍과 검증의 충돌 — 홍기흥

- **문제**: LLM 토큰을 바로 흘려보내면 빠르지만, 검증 전 문장이 화면에 먼저 나간다.
- **해결**: 답변을 완성하고 검증한 뒤 SSE로 조각내어 보낸다. 체감 속도는 약간 손해지만 금융 서비스에서는 **정확성**을 택했다.

### 7.6 형태소 분석기 없는 한국어 검색 — 박미금

- **문제**: "한빛반도체의"와 "한빛반도체", "배당금"과 "현금배당"이 서로 다른 단어로 취급됐다.
- **해결**: 어절에서 조사를 떼고, 한글은 2글자씩 잘라(2-gram) 함께 색인한다. 외부 라이브러리 없이 Windows에서도 바로 동작한다.

### 7.7 멀티턴 보완이 엉뚱하게 동작 — 최강남 (QA에서 발견)

- **문제**: "오늘 점심 메뉴 추천"에 직전 대화의 종목명이 붙었다. 처음엔 "짧은 질문"도 보완 대상이었기 때문.
- **해결**: "그 회사·이 종목·거기" 같은 **지시어가 있을 때만** 보완하도록 조건을 좁혔다.

---

## 8. 설계 결정과 트레이드오프

| 결정 | 택한 것 | 포기한 것 | 이유 |
|---|---|---|---|
| 기본 LLM | 모의 추출형 LLM | 자연스러운 문장 | 키 없이 수업·시연·채점이 흔들리지 않음, 환각 0 |
| 임베딩 | 해시 임베딩 | 진짜 의미 검색 | 결정적·무료. 교체 지점(`HashEmbedder`)만 바꾸면 됨 |
| 색인 저장소 | 메모리 — `DATABASE_URL` 이 있으면 PostgreSQL+pgvector 에 지문 캐시(같으면 파싱·임베딩 건너뜀), `NEO4J_URI` 가 있으면 GraphRAG 를 Neo4j 에 싣는다. 미설정·실패 시 파일·인메모리로 자동 전환 | 대용량 확장성 | 문서 10종에는 충분, 시작 수십 ms |
| 스트리밍 | 검증 후 전송 | 첫 글자 속도 | 검증 전 문장 노출 방지 |
| 권한 밖 응답 | "근거 없음"으로 통일 | 친절한 안내 | 문서 존재 여부 숨김 |
| 인가 서버 | 데모용 미니 AS 직접 구현 | Keycloak 등 OIDC 제품 | 커리큘럼 Day009와 같은 구조라 학습 연결. 운영은 OIDC로 교체 |
| 서비스 구조 | `RagService` 하나로 집중 | 계층 분리의 유연성 일부 | 화면·API·평가·테스트가 같은 로직을 공유 |

---

## 9. 테스트 방법과 결과

### 테스트 피라미드

| 층 | 대상 | 개수 | 파일 |
|---|---|---|---|
| 단위 | 파서 4종(HWPX·OCR 포함), 마스킹 2종, 청킹 비교, OCR 폴백 체인, 연도 인식 | 10 | `test_ingest.py` |
| 정책·서비스 | 투자권유 감지 7종, 인용 검사(중복 보고·걸러낸 초안 분리), 재번호, 거절 인용, 멀티턴, 역할별 답변 차이 | 15 | `test_policy_rag.py` |
| LLM 장애 | 404·429 대체 모델, 키 노출 차단, 근거 없음 인식, 오류 안내(notice) | 9 | `test_llm_errors.py` |
| 검색 | 코드 검색, 리랭킹, 권한 필터(골든셋 전체), 감사자 권한, 그래프 검색 채널 | 5 | `test_search.py` |
| 그래프 | 엔티티·관계 추출, 스키마 검증, 정규화, 인용 해석 | 5 | `test_graph.py` |
| API | **인증 실패 6종**, 입력 검증, 역할별 문서 수, SSE 순서, Rate limit, 기록, **step-up·PRM 발견 체인** | 8 | `test_api.py` |
| OAuth | PKCE 전체 플로우, 코드 1회용, verifier 불일치, redirect_uri 정확히 일치, 역할 scope 상한, invalid_target, aud 바인딩, insufficient_scope, 로그인 잠금·실패 횟수 초기화·계정별 솔트·기본 scope·step-up 10분 토큰과 감사 기록 | 14 | `test_oauth.py` |
| 저장소 | 맥락·원장 계약(지워도 감사 기록 유지·세션 분리·개인정보 가림), 20턴 자르기, 30분 TTL, 연결 실패 대체, Upstash TLS, 감사 API | 7 (+6) | `test_storage.py` |
| 지식 색인 DB | 원천 지문 결정성, PostgreSQL/pgvector 왕복, 재기동 시 저장 색인 재사용, Neo4j 연결 실패 대체·scope 동기화 | 7 (+2) | `test_pgindex.py` |
| 품질 | 골든셋 30 + 유출 점검 6 + 개인정보 원문 검사 | 1 | `test_eval.py` |

`(+8)`은 실제 PostgreSQL·Redis 가 있어야 도는 테스트입니다(재시작 후 유지·마이그레이션 재실행·멱등 기록·세션 만료·pgvector 색인 왕복 2개·Redis TTL·둘 다 사용).
`TEST_DATABASE_URL` · `TEST_REDIS_URL` 을 주면 임시 스키마(`sr_test_…`)·키 접두어를 만들어 돌고 끝나면 지웁니다.
이 PC에서는 pgserver PostgreSQL 16으로 **87 passed · 2 skipped**를 확인했습니다. 대화 원장·맥락은 앞선 작업에서 운영 Neon(PostgreSQL 18, 풀러)·Upstash 왕복을 확인했고, 새 pgvector 색인과 Neo4j 거울의 실제 Neon·AuraDB 연결은 아직 미검증입니다.

```bash
.venv\Scripts\python -m pytest -q        # 81 passed, 8 skipped in ~21s (skip = 실제 DB·Redis 테스트)
.venv\Scripts\python -m eval.run_eval    # eval/report.md · report.json
```

### 인증 실패 6종 (Day022, OAuth 리소스 서버 기준)

토큰 없음 · 형식 오류 · 서명 위조(다른 키) · 만료 · audience 불일치(토큰 무단 전달 차단) · issuer 불일치 → 모두 401. 인가 서버 단계에서는 틀린 비밀번호(access_denied) · PKCE verifier 불일치 · 인가 코드 재사용 · redirect_uri 불일치 · 역할 밖 scope · 미등록 resource(invalid_target) 도 400/401로 거절한다.

### 품질 지표 (Ragas 정의를 오프라인으로 계산)

| 지표 (Day043 품질 게이트 ≥ 0.85) | 결과 | 통과 |
|---|---|---|
| Faithfulness (근거 충실도) | 0.880 | 통과 |
| Answer relevancy (답변 관련성) | 0.942 | 통과 |
| Context precision (근거 정밀도) | 1.0 | 통과 |
| Context recall (근거 재현율) | 0.947 | 통과 |
| 골든셋 성공 | 30/30 | 통과 |
| 거부 정확도 | 1.0 | — |
| 정보 유출 | 0건 | 0건 |

> 지표 계산은 Ragas의 정의를 오프라인으로 근사한 `eval/ragas_lite.py`가 한다. faithfulness 0.88은 추정 표현(“추정” 문장이 근거와 숫자 단위가 달라 일부 미지지로 집계) 때문이며, 게이트 0.85는 통과한다.

### 검색 방식 비교 (Day042)

| 방식 | Top-1 | Recall@4 |
|---|---|---|
| BM25 단독 | 0.96 | 1.0 |
| 벡터 단독 | 0.88 | 1.0 |
| 하이브리드(BM25+벡터) | 0.96 | 1.0 |
| 하이브리드+그래프+리랭킹 | 0.96 | 1.0 |

> 솔직한 해석: 문서가 10종이라 모든 방식이 상한에 가깝습니다. 그래프 채널은 벡터가 놓친 스캔 문서 청크를 끌어올리는 사례가 관찰됩니다. 벡터 단독은 "발간 전 자료를 PB센터에 전달할 수 있어?"에서 "PB센터"라는 글자에 끌려 고객 메모를 1위로 올렸고, 하이브리드가 이를 바로잡았습니다.

자세한 내용: [docs/05_테스트.md](docs/05_테스트.md)

---

## 10. 보안과 개인정보

| 위협 (OWASP LLM Top 10) | 대응 | 확인 |
|---|---|---|
| LLM02 민감정보 노출 — 발간 전 자료 | 검색 전 문서·문단 권한 필터, 존재 여부 숨김 | 유출 점검 6종 0건 |
| LLM02 민감정보 노출 — 고객 개인정보 | 색인 전 마스킹 4종 | 색인 내 원문 0건 |
| LLM06 과도한 위임 — AI의 매매 판단 | 매매 권유 감지 → 규정 인용 거절 | 골든셋 G16~G18 |
| LLM09 허위 정보 — 환각 | 문장별 출처 검증, 실패 시 대체 | Faithfulness 0.88 (게이트 통과) |
| LLM10 무제한 소비 | 사용자별 1분 30회 제한 | `test_rate_limit` |
| 인증 우회·토큰 무단 전달 | PKCE(코드 가로채기 차단), aud 바인딩(RFC 8707), redirect_uri 정확히 일치, 코드 1회용 | 인증 실패 6종 + OAuth 플로우 테스트 8종 |
| 비밀 값 노출 | `.env` 분리, `.gitignore` 등록 | 저장소에 키 없음 |
| 무차별 대입·계정 탈취 | 계정별 솔트 PBKDF2, 연속 5회 실패 시 5분 잠금(429 + Retry-After), 없는 아이디도 같은 시간 해시 | `test_lockout_after_repeated_failures` |
| 열어 둔 화면에서 민감 권한 사용 | `audit:read` 권한 상승은 비밀번호 재입력 + 10분 토큰, 로그인·실패·잠금·권한 상승 감사 기록 | `test_step_up_token_is_short_lived_and_audited` |

---

## 11. 성능과 비용

| 항목 | 값 | 측정 방법 |
|---|---|---|
| 색인 생성 (문서 10종 → 청크 48개) | 약 40ms | 서버 시작 로그 `index_ready` |
| `/chat` 응답 시간 | p50 10ms · p95 12ms | TestClient 25회 (모의 모드, 인증 포함) |
| 평가 전체 (골든셋 30 + 유출 6) | 약 0.5초 | `eval.run_eval` |
| 답변당 비용 | 모의 0원 · Gemini 2.5 Flash 기준 약 0.3~1원 | 화면 하단 표시, `estimate_usage()` |
| 코드 규모 | Python 약 1,800줄 | `app` `ui` `eval` `tests` |

---

## 12. API

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/health` | - | 상태, 청크 수, 모델, 기록 저장소 |
| GET | `/.well-known/oauth-protected-resource` | - | PRM(RFC 9728): 인가 서버 주소·지원 scope |
| GET | `/me` | Bearer | 내 정보·scope |
| GET | `/documents` | Bearer | 내 권한으로 보이는 문서, 가려진 문단 수, 마스킹 건수 |
| POST | `/search` | Bearer + 제한 | 검색 후보의 BM25·벡터·그래프·RRF·리랭크 순위 |
| POST | `/chat` | Bearer + 제한 | 답변·인용·거절 유형·검색 과정·비용 |
| POST | `/chat/stream` | Bearer + 제한 | SSE: `meta` → `token`×N → `done` |
| GET·DELETE | `/history` | Bearer | 대화 기록 조회·삭제 |
| GET | `/audit/conversations` | Bearer + `audit:read` | 준법감시 전용 활동 조회 — scope 없으면 `403 insufficient_scope` + 필요 scope 힌트(step-up) |
| GET | `/eval/report` | Bearer | 최근 품질 평가 |

인가 서버(포트 8001): `GET /.well-known/oauth-authorization-server` 메타데이터 · `POST /authorize` 인가 코드(PKCE S256) · `POST /token` 코드↔토큰 교환 · `GET /jwks.json` 공개키. 토큰은 RS256, `aud`가 리소스로 묶인다.

Swagger: http://localhost:8000/docs

---

## 13. 실행 방법

**Windows 더블클릭**: `run.bat` (가상환경 생성 → 설치 → 인가 서버·API·화면 실행 → 브라우저 열기)

**터미널**:

```bash
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m eval.run_eval
.venv\Scripts\python -m uvicorn app.aserver:app --port 8001        # 터미널 1: 인가 서버
.venv\Scripts\python -m uvicorn app.main:app --port 8000           # 터미널 2: 리소스 API
.venv\Scripts\python -m streamlit run ui/app.py --server.port 8501 # 터미널 3
```

**Streamlit 단독 실행도 가능**: 화면 프로세스가 API를 자동으로 자식 프로세스로 기동합니다(`boot_api()`). 수업에서는 두 터미널 구조를 그대로 쓰는 것이 아키텍처 이해에 좋습니다.

**Streamlit Community Cloud 배포**: 저장소를 GitHub에 push한 뒤 진입점을 저장소 루트의 `streamlit_app.py`로 지정하면 됩니다. 클라우드에서도 인가 서버와 FastAPI가 자식 프로세스로 실제 기동되어 OAuth 2.1 PKCE·SSE·Rate Limiting이 그대로 동작합니다(외부에 열리는 포트는 Streamlit 하나뿐이라 브라우저 리다이렉트 대신 Streamlit이 사용자 에이전트 역할을 겸해 PKCE 전 과정을 수행합니다 — 단순화는 docs/03_설계.md 참고). 절차와 파일 규칙은 [docs/06_배포.md](docs/06_배포.md) 6.1-C절 참고.

**Docker**: `docker compose up --build` (api·ui·redis·postgres, healthcheck 순서 기동)

**대화 기록 DB**: `.env` 에 `REDIS_URL`(Upstash 등) · `DATABASE_URL`(Neon 무료 등급 등)을 넣으면 각각 대화 맥락 · 대화 원장으로 쓰입니다. 비우면 메모리. API 가 기동할 때 Alembic 마이그레이션으로 테이블을 자동으로 만듭니다(직접 하려면 `.venv\Scripts\alembic upgrade head`).

시연 계정 (비밀번호 `demo1234`): `kim.pb` 김모란(PB) · `lee.analyst` 이오리(애널리스트) · `park.comp` 박미금(준법감시)

실제 LLM: `.env.example` → `.env` 복사 후 `OPENAI_API_KEY`(우선) 또는 `GEMINI_API_KEY` 입력

---

## 14. 폴더 구조

```text
stockpick-rag/
├─ app/              백엔드와 RAG 엔진
│  ├─ main.py        리소스 서버: 엔드포인트·PRM·step-up         (홍기흥)
│  ├─ aserver.py     인가 서버: 인가 코드·PKCE·RS256·JWKS         (홍기흥)
│  ├─ auth.py        JWKS 검증·scope, 시연 계정                   (홍기흥)
│  ├─ pkce.py        RFC 7636 verifier·challenge                  (홍기흥)
│  ├─ llm.py         모의 LLM / Gemini·OpenAI, 비용 계산          (홍기흥)
│  ├─ memory.py      대화 맥락(Redis·메모리) + 원장 선택, 멀티턴  (홍기흥)
│  ├─ db.py          PostgreSQL 대화 원장, Alembic 자동 적용      (홍기흥)
│  ├─ parsers.py     MD·XLSX·HTML·HWPX 파서, 문단 권한            (이오리)
│  ├─ ocr.py         스캔 OCR 신뢰도 폴백 체인                    (이오리)
│  ├─ masking.py     개인정보 마스킹                              (이오리)
│  ├─ chunking.py    section / fixed 청킹                         (이오리)
│  ├─ index.py       비동기 병렬 색인                             (이오리)
│  ├─ textutil.py    한국어 토큰화                                (박미금)
│  ├─ embedding.py   해시 임베딩                                  (박미금)
│  ├─ bm25.py        BM25                                         (박미금)
│  ├─ retriever.py   권한 필터 → BM25+벡터+그래프 → RRF → 리랭킹  (박미금)
│  ├─ graph.py       엔티티·관계 추출, 그래프 검색 채널           (박미금)
│  ├─ policy.py      투자권유 감지, 인용 검증                     (김모란)
│  └─ rag.py         RAG 서비스                                   (김모란)
├─ ui/               Streamlit 화면: app(부팅·라우터) · sp_client · sp_kit · sp_shell · sp_public · sp_work
│                    + theme.css · tailwind.css(npm run build:css 로 생성·커밋) · assets(로고·파비콘)   (최강남)
├─ eval/             골든셋 30 · ragas_lite 4지표 · 품질 게이트   (최강남)
├─ tests/            pytest 89개 수집                                  (최강남)
├─ data/             가상 문서 10종(HWPX·스캔 포함) + manifest    (이오리)
├─ docs/             단계별 문서 + 화면 캡처
├─ streamlit_app.py  Streamlit Cloud 배포용 진입점                (홍기흥)
└─ run.bat · Dockerfile · docker-compose.yml · requirements.txt
```

---

## 15. 한계와 개선 계획

| 한계 | 영향 | 개선 계획 |
|---|---|---|
| 해시 임베딩은 의미를 모름 | 사전에 없는 동의어를 놓침 | 실제 임베딩 모델로 교체 후 비교표 재작성 |
| 인가 서버는 데모용 단일 인스턴스 | 키 회전·다중 클라이언트 등 운영 기능 없음 | Keycloak 등 OIDC 제품으로 교체 (Day010) |
| 그래프는 규칙 기반 추출 | 표현이 규칙에서 벗어나면 관계를 놓침 | LLM 추출 + Neo4j 실질의·검색 결합(현재 Neo4j는 탐색용 거울) |
| 매매 권유 감지가 정규식 | 돌려 말하는 질문을 놓칠 수 있음 | LLM 분류기 + Guardrails (최종 프로젝트, Day089) |
| 문서 10종 | 검색 방식 간 차이가 작게 보임 | 문서 수백 건으로 확대 |
| 검색은 항상 인메모리 | 대용량에서는 적재 메모리·초기 융합 비용이 커짐. pgvector 색인은 공유 캐시 용도 | pgvector SQL 유사도 검색으로 점진 전환 (Day014) |
| Docker 미검증 | 작성 PC에 Docker 없음 (Redis·PostgreSQL 은 Upstash·Neon·로컬 PostgreSQL 로 검증) | Docker 환경에서 compose 검증 |
| 대화 원장 보존 기간·암호화 정책 없음 | 데모 데이터라 무기한 보존, 평문 | 보존 주기 배치 삭제·열 단위 암호화·접근 감사 (운영 규정에 맞춰) |
| 프롬프트 인젝션 방어 없음 | 사내 문서만 써서 위험은 낮음 | 외부 데이터가 들어오는 최종 프로젝트에서 방어 (Day087~088) |
| 로그인은 과정 범위(Day009~017)까지 | 2단계 인증·사내 SSO·접속기록 보관 기준 미구현, 잠금 상태는 프로세스 메모리 | `docs/06` '상용 전환 체크리스트 — 로그인·접근 통제' 순서로 사내 IdP(OIDC)·MFA·공유 잠금 저장소 |

### 최종 프로젝트(stockpick)로 확장

| 지금 | 최종 프로젝트 |
|---|---|
| 메모리 색인 | Knowledge Lake (pgvector + 원문) |
| `/search` API | 지식 조회 **MCP Tool** |
| 데모용 미니 인가 서버 | OIDC 제품(Keycloak), MCP 인가·OBO(하위 서비스가 생기는 최종 프로젝트) |
| 단일 RAG 흐름 | LangGraph 멀티에이전트 (수집 → 분석 → Critic → 리포트) |
| 매매 권유 거절 | 매수 주문 **HITL 승인** |
| 골든셋 30 | 평가 4종·시뮬레이션·Release Gate 8종 |

---

## 16. 회고

| 이름 | 배운 점 |
|---|---|
| 김모란 | "거절"도 출처를 다는 답변으로 설계해야 사용자가 납득한다. 정책은 프롬프트가 아니라 코드로 강제해야 모델이 바뀌어도 지켜진다. |
| 이오리 | 표 데이터는 열 이름까지 문장에 남겨야 검색된다. 마스킹은 청킹보다 먼저 해야 어디에도 원문이 남지 않는다. |
| 박미금 | 권한 필터의 위치 하나가 보안을 좌우한다. 리랭킹은 후보를 줄인 뒤에 써야 비용과 품질을 함께 잡는다. |
| 홍기흥 | 의존성 순서(인증 → 제한)를 잘 짜면 엔드포인트 코드는 비즈니스 로직만 남는다. 외부 LLM 장애에도 서비스가 멈추지 않아야 한다. |
| 최강남 | 골든셋을 먼저 만들어 두니 고칠 때마다 숫자로 확인할 수 있었다. 멀티턴 버그는 사용자처럼 엉뚱한 질문을 던져 봐야 찾을 수 있었다. |

---

## 17. 문서

| 단계 | 문서 |
|---|---|
| 1. 기획 | [docs/01_기획.md](docs/01_기획.md) — 문제 정의, 페르소나, 목표 지표, 범위, 업무 분담 |
| 2. 분석 | [docs/02_분석.md](docs/02_분석.md) — 요구사항, 데이터·권한 매트릭스, 위험 분석 |
| 3. 설계 | [docs/03_설계.md](docs/03_설계.md) — 아키텍처, 처리 순서, 권한 모델, 점수 설계, API, 화면 |
| 4. 구현 | [docs/04_구현.md](docs/04_구현.md) — 모듈별 구현과 개선 이력 |
| 5. 테스트 | [docs/05_테스트.md](docs/05_테스트.md) — 전략, 골든셋, 지표, 유출 점검, 화면 확인 |
| 6. 배포 | [docs/06_배포.md](docs/06_배포.md) — 실행 방법, 점검표, 발표 시나리오, KPT |
| 부록 | [docs/00_커리큘럼_Day_매핑.md](docs/00_커리큘럼_Day_매핑.md) — 기술 ↔ Day ↔ 코드 위치 |

> 모든 회사·종목·고객·인물 정보는 교육용 가상 데이터이며, 실제 투자 판단에 사용할 수 없습니다.
