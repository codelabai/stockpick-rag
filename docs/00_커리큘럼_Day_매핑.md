# 부록. 커리큘럼 Day ↔ 기술 ↔ 코드 위치 대응표

이 프로젝트에 들어간 기술이 **과정의 몇 번째 Day 수업**에서 배운 것인지, **어느 파일의 어느 부분**에 있는지 정리했다.
학생은 막히는 기능이 있으면 해당 Day 교안을 다시 보면 된다.

## 1. 백엔드 기초 (Day002~022)

| Day | 수업 주제 | 이 프로젝트에서 쓰인 곳 | 파일 |
|---|---|---|---|
| Day002 | Advanced Python 비동기 | 문서 10종을 `asyncio.gather` + `asyncio.to_thread`로 병렬 파싱 | `app/index.py` `build_async()`, `_load_doc()` |
| Day003 | LLM API (스트리밍·구조화 출력·tool use) | Gemini/OpenAI 호출, `temperature=0`, 시스템 프롬프트 분리 | `app/llm.py` `RemoteLLM` |
| Day004 | 골든 평가셋·비용 계산 | 답변마다 입력/출력 토큰과 원화 비용 계산, 골든셋의 출발점 | `app/llm.py` `estimate_usage()`, `eval/golden.jsonl` |
| Day005 | AI 거버넌스·OWASP LLM Top 10 | 매매 권유 차단(과도한 위임 방지), 출처 강제(환각 방지), 민감정보 노출 방지 | `app/policy.py`, `app/masking.py` |
| Day006 | FastAPI 프로젝트 구조 | `app/` 패키지 분리, `lifespan`에서 색인 1회 생성 | `app/main.py`, `app/config.py` |
| Day007 | 의존성 주입·Pydantic v2 | `Depends(current_user)`, `Depends(rate_limit)`, `Depends(svc)`, `AskIn`·`LoginIn` 검증 | `app/main.py`, `app/auth.py` |
| Day008 | SSE·WebSocket 스트리밍 | `/chat/stream` → `meta` → `token`×N → `done` 이벤트 | `app/main.py` `chat_stream()`, `ui/app.py` `stream_chat()` |
| Day009 | OAuth 2.1 + PKCE | 인가 코드 + PKCE S256 + RS256·JWKS 미니 인가 서버. 코드 1회용·redirect_uri 정확히 일치 | `app/aserver.py` `app/pkce.py` |
| Day011 | PRM (RFC 9728) | `/.well-known/oauth-protected-resource` + 401 `WWW-Authenticate` 힌트 → 클라이언트 자동 발견 | `app/main.py` `test_prm_discovery_chain` |
| Day012 | Resource Indicator (RFC 8707) | 토큰 요청의 `resource=` → `aud` 바인딩, 미등록 resource는 `invalid_target` | `app/aserver.py` `test_aud_binding_in_issued_token` |
| Day013 | Confused Deputy 차단 | 다른 리소스용 토큰(aud 불일치)은 리소스 서버가 거절 — 토큰 무단 전달 무력화 | `tests/test_api.py` aud 불일치 케이스 |
| Day016 | Scope challenge·Step-up | 준법감시 전용 `/audit/conversations` — 권한 없으면 `403 insufficient_scope` + 필요 scope 힌트 | `app/main.py` `test_stepup_audit_endpoint` |
| Day010 | Rate limiting·구조화 로깅 | 사용자별 1분 30회 제한(429), 요청마다 JSON 로그와 `x-request-id` | `app/main.py` `rate_limit()`, `access_log()` |
| Day015 | Redis 대화 상태 | 대화 맥락 — 최근 20턴(LTRIM) · 30분 TTL(EXPIRE). REDIS_URL 없으면 원장에서 읽음 | `app/memory.py` `RedisContext` |
| Day014 | PostgreSQL | 대화 원장(감사 기록) — 세션·턴 테이블, 저장 함수로 왕복 1회 기록. DATABASE_URL 없으면 메모리 | `app/db.py` `PostgresLedger` |
| Day020 | Alembic DB 마이그레이션 | 테이블은 리비전 `0001`로만 생성·변경, API 기동 시 자동 적용(advisory lock) | `alembic.ini` `migrations/` |
| Day019 | docker compose healthcheck | api·redis 헬스체크 후 ui 기동 | `docker-compose.yml` |
| Day020 | Streamlit 채팅 UI | 랜딩·데스크 접속 + 리서치 챗·지식 베이스·검색 과정·품질·준법 감사 | `ui/app.py`, `ui/sp_*.py`, `ui/theme.css` |
| Day022 | 인증 실패 6종 테스트 | 토큰 없음·형식 오류·서명 위조·만료·audience 불일치·issuer 불일치 (+ OAuth 플로우 거절 6종) | `tests/test_api.py` `tests/test_oauth.py` |

## 2. LLM·고급 RAG (Day023~043)

| Day | 수업 주제 | 이 프로젝트에서 쓰인 곳 | 파일 |
|---|---|---|---|
| Day023 | 프롬프트 엔지니어링 | "출처에 있는 내용만, 문장마다 [번호], 매매 판단 금지" 규칙형 시스템 프롬프트 | `app/llm.py` `SYSTEM_PROMPT` |
| Day024 | 문서 인입 도구 비교 | 형식별 파서를 표(`PARSERS`)로 등록해 교체 가능하게 설계 | `app/parsers.py` |
| Day026 | XLSX·HTML 파싱 | 공시 XLSX의 한 행 → "열이름: 값" 문장, 규정 HTML의 조항 제목 보존 | `app/parsers.py` `parse_xlsx()`, `parse_html()` |
| Day028 | 청킹 전략 비교 | 섹션 경계 + 문장 단위 분할(기본) vs 고정 길이(대조군) | `app/chunking.py`, `tests/test_ingest.py` |
| Day029 | 개인정보 마스킹·메타데이터 | 4종 마스킹, `manifest.json`의 문서 메타데이터(분류·날짜·종목·권한) | `app/masking.py`, `data/manifest.json` |
| Day030 | 임베딩 모델 비교 | 키 없이 동작하는 해시 임베딩(768차원) + 동의어 묶음. 실제 모델로 교체 지점 | `app/embedding.py` |
| Day031 | 하이브리드 검색 (Vector + BM25) | BM25 직접 구현 + 벡터 → RRF(k=60) 융합 | `app/bm25.py`, `app/retriever.py` |
| Day032 | 리랭킹 | 핵심어 포함률·벡터 유사도·종목 일치로 후보 10개 재정렬 | `app/retriever.py` `rerank_score()` |
| Day033 | 문서 단위 ACL | `manifest.json`의 `roles`, 준법감시는 감사 목적으로 전체 열람 | `app/index.py` `Chunk.visible_to()` |
| Day034 | 청크 단위 권한 필터 | `<!-- acl: analyst -->` 문단 권한, **검색 전에** 필터 | `app/parsers.py`, `app/retriever.py` `search()` |
| Day035 | 답변 거부 정책·인용 무결성 | 매매 권유 거부, 근거 부족 거부, 출처 번호·근거 비율 검사, 인용 번호 재정렬 | `app/policy.py`, `app/rag.py` |
| Day039 | 골든 데이터셋 25문항 | 역할별 정상 질문 19 + 거부 질문 5 + 감사 1 | `eval/golden.jsonl` |
| Day040 | Ragas 지표 | Faithfulness·Answer relevancy·Context recall·Context precision 오프라인 근사 | `eval/run_eval.py` |
| Day041 | 정보 유출 0건 검증 | 권한 밖 질문 6종, 색인 내 개인정보 원문 검사 | `eval/run_eval.py` `LEAK_PROBES` |
| Day042 | 검색·권한·비용 비교 리포트 | BM25 단독·벡터 단독·RRF·RRF+리랭킹 비교, 답변별 비용 | `eval/report.md`, 화면 품질 대시보드 |

## 3. RAG 프로젝트 일정 (Day044~055)과 문서 단계

| Day | 일정 | 이 프로젝트의 산출물 | 문서 |
|---|---|---|---|
| Day044 | 킥오프·주제 제출 | 문제 정의, 사용자, 목표 지표 | 01_기획 |
| Day045 | 요구사항·아키텍처 | 요구사항 표, 권한 모델, 아키텍처 | 02_분석, 03_설계 |
| Day046 | 인입 파이프라인 | 파서·마스킹·청킹·색인 | 04_구현 2~3절 |
| Day047 | 검색 품질·권한 | 하이브리드·리랭킹·권한 필터 | 04_구현 4절 |
| Day048 | 답변 생성·인용 | 정책·LLM·인용 검증 | 04_구현 5절 |
| Day049 | UI·대화 기록 | Streamlit 화면, 멀티턴 | 04_구현 6~7절 |
| Day050 | 평가·개선 | 골든셋·지표·개선 기록 | 05_테스트 |
| Day051 | 통합 테스트·보안·발표 준비 | pytest 30개, 유출 점검 | 05_테스트 |
| Day052~053 | 리허설·중간 발표 | 시연 시나리오 | 06_배포 4절 |
| Day054~055 | 리팩터링·회고 | 최종 프로젝트 연결 계획 | 06_배포 5절 |

## 4. 적용하지 않은 수업과 이유

| Day | 주제 | 이유 / 다른 예시 프로젝트 |
|---|---|---|
| Day017 | OBO | 하위 서비스 호출이 없어 이 프로젝트에는 해당 없음. MCP 서버를 호출하는 최종 프로젝트 **stockpick**에서 적용 |
| Day014 | pgvector (벡터 색인) | PostgreSQL 은 대화 원장에 쓰고, 색인은 데이터가 작아 메모리. 문서 수만 건 이상이면 `index.py`의 저장소를 pgvector로 교체 |
| Day025 | HWP 파싱 | HWPX(ZIP+XML) 내부통제규정 파싱 — 조(條) 단위 분할, 표 구조 추출 | `app/parsers.py` `parse_hwpx()` |
| Day027 | 스캔 PDF OCR | 텍스트층 → 빠른 OCR → 정확한 OCR → 사람 검토 신뢰도 폴백 체인. `needs_review`는 색인 제외 | `app/ocr.py` |
| Day036~037 | GraphRAG | 제약 스키마 엔티티·관계 추출, 그래프가 BM25·벡터와 함께 검색의 세 번째 채널 (Day031 vector+BM25+graph 결합). Text2Cypher·Neo4j는 **carpick-rag**에서 | `app/graph.py` `app/retriever.py` |
