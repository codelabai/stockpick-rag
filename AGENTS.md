# stockpick-rag — 작업 메모

한빛증권(가상) 사내 리서치 지식 챗봇. RAG 프로젝트(과정 Day002~043 범위 — LangGraph·MCP·A2A 없음).
라이브: https://stockpick-rag.streamlit.app (진입점 `streamlit_app.py`, 저장소 루트)

## 실행 · 검증

```
py -3.11 -m venv .venv && set PYTHONUTF8=1 && .venv\Scripts\pip install -r requirements.txt   # requirements.txt 한글 주석 → UTF-8 모드 필수
.venv\Scripts\python -m streamlit run ui/app.py --server.port 8501   # boot_api() 가 인가 서버(:8001)·API(:8000)를 자식으로 띄움
PYTHONUTF8=1 .venv/Scripts/python -m pytest tests -q                # 81 passed, 8 skipped (~21초) — skip 은 실제 DB·Redis 테스트. TEST_DATABASE_URL(pgserver)이면 87 passed, 2 skipped
.venv/Scripts/python -m pyflakes app ui eval tests streamlit_app.py
PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval                  # eval/report.json·md 덮어씀 (커밋본은 gemini-2.5-flash 결과)
npm install && npm run build:css                                     # ui/*.py 의 Tailwind 클래스를 바꿨으면 반드시 — ui/tailwind.css 커밋
```

- 테스트는 `run(write=False)` 라 리포트를 덮어쓰지 않는다. 리포트 갱신은 eval 을 직접 실행할 때만.
- 실제 DB·Redis 테스트: `TEST_DATABASE_URL=… TEST_REDIS_URL=… pytest tests/test_storage.py` — 임시 스키마 `sr_test_*`·키 접두어를 만들고 지운다(운영 주소를 넣어도 안전).
  로컬 PostgreSQL 은 pgserver(venv 에만 설치, requirements 아님)로 — 띄운 파이썬 프로세스가 살아 있어야 하니 같은 프로세스에서 pytest.main() 을 부른다.
- 마이그레이션: `.venv\Scripts\alembic upgrade head` (API 기동 시 자동). 테이블 변경은 `migrations/versions/` 새 리비전으로만.
- 계정(비밀번호 demo1234): kim.pb(PB) · lee.analyst(애널리스트, 발간 전 초안) · park.comp(준법감시, audit:read step-up 가능).
- 로그인: 아이디·비밀번호 폼(scope 를 비워 요청 → 인가 서버가 역할별 기본 scope). 시연 계정 목록은 `DEMO_LOGIN=1`(기본)일 때만 — 이때 폼은 시연 계정이 주인공이라 접힌 칸에 두고(로그인 실패 시 펼침), `DEMO_LOGIN=0` 이면 폼을 펼쳐 둔다. 연속 5회 실패 시 5분 잠금(`aserver.FAILS`), 계정별 솔트(`CREDENTIALS`), `audit:read` step-up 은 비밀번호 재입력 + 10분 토큰(만료되면 화면이 기본 토큰으로 복귀), 로그인 감사는 `state_dir/auth_audit.jsonl`(기본 data/state, 테스트는 임시 폴더).

## 화면 구조 (ui/)

- `app.py` 부팅·라우터 · `sp_client` 세션·API·OAuth PKCE·step-up · `sp_kit` 자산·전광판·배지·리서치 노트
  · `sp_shell` 상단바·페이지 머리·푸터 · `sp_public` 랜딩·데스크 접속 · `sp_work` 챗·지식 베이스·검색 과정·품질·준법 감사
- 화면 이동은 `ss.page` + `go()`. `go()` 는 `scroll_top` 을 세워 다음 실행에서 stMain 을 맨 위로 올린다(st.html unsafe_allow_javascript).
- 글꼴: Pretendard(config.toml) · Noto Serif KR · JetBrains Mono(`sp_kit.WEB_FONTS`). 아이콘 Font Awesome 6.5.2 free — 새 이름은 free 세트에 있는지 확인.

## 주의 (겪은 것)

- HTTP 클라이언트는 `httpx2` — `import httpx2 as httpx` 별칭으로 쓴다. httpx 는 2024년 이후 유지보수 중단이라 Pydantic 팀이 httpx2(httpx 0.28.1 포크, API 동일)로 인수했고, httpx 만 있으면 starlette TestClient 가 StarletteDeprecationWarning 을 낸다. 둘은 공존 가능하니 다른 패키지가 httpx 를 요구해도 문제없다.
- `theme.css` 에 왼쪽 꺾쇠 문자 금지(주석 포함) — st.html DOMPurify 가 style 태그를 통째로 지운다. 인라인 SVG·data:image/svg+xml img 도 지워짐 → 로고는 CSS 배경.
- Streamlit 기본 `p, ol, ul, dl { margin-bottom: 1rem; font-size: 1rem }` 과 `.st-emotion-cache ul { padding-left: 2rem }` 을 theme.css 가 덮는다.
  그 규칙의 특이도가 Tailwind 보다 높으니 **ul·ol·p 에 padding/mb 유틸리티를 쓰지 말고** 감싸는 div 에 준다.
- 위젯을 담는 컨테이너 키의 `.` 은 클래스에서 `-` 가 된다(`key="in_kim.pb"` → `.st-key-in_kim-pb`).
- UI 파이썬(sp_*.py)·config.toml 을 고치면 Streamlit 재시작해야 반영된다. CSS 는 매 실행 다시 읽는다.
- `/health` 의 build 는 **기동 시점** 코드 해시(`BUILD`) — 요청마다 계산하면 옛 프로세스도 새 해시를 보고해 boot_api 가 좀비를 채택한다(2026-12-14 수정).
- boot_api 의 netstat 출력은 한글 Windows 에서 cp949 → `errors="replace"` 없이 읽으면 stdout 이 None 이 된다.
- Streamlit 채팅 rerun 중 chat_input 이 잠깐 두 개 보이는 건 일시적이다. Playwright 캡처는 `data-stale` 이 사라질 때까지 기다릴 것.
- 화면 전체 캡처: stMain 이 내부 스크롤이라 full_page 가 뷰포트만 찍는다 → 뷰포트 높이를 크게 잡는다.
- **config.toml `font = "이름:URL"` 뒤에 `, sans-serif` 를 붙이지 말 것** — Streamlit 이 콜론 뒤 전체를 URL 로 읽어 `…min.css,%20sans-serif` 를 요청하고 실패해, Pretendard 가 한 번도 로드되지 않았다(2026-12-14 발견, 화면 전체 한글이 시스템 글꼴이었다). 확인: `document.fonts` 에 'Pretendard Variable' 이 loaded 로 있는지.
- 코드체(`--mono`, Tailwind `font-mono`)에는 한글 대체 글꼴로 Pretendard 를 둔다. JetBrains Mono 에 한글이 없어 Windows 고정폭 글꼴(굴림체 계열)로 떨어지면 작은 글자가 뭉개진다. 한글이 들어가는 라벨은 0.72rem 이상, 자간 0.05em 이하.
- **LLM 오류를 화면에 그대로 쓰지 말 것** — httpx 예외 문자열에 요청 URL 이 들어가고, Gemini 키를 `params={"key": …}` 로 보내면 키가 화면에 노출된다(2026-12-15 라이브 사건). 키는 `x-goog-api-key` 헤더, 오류는 `llm.safe_error()`.
- `gemini-2.5-flash` 는 2026-12 새 사용자에게 404. 기본값 `gemini-3.5-flash-lite`(`GEMINI_MODEL` 로 변경). 테스트는 `conftest.py` 가 키를 비워 모의 모드 고정 — 실제 키가 있으면 평가가 비결정적이 된다.
- 대화 기록 = **대화 맥락**(Redis, 20턴·30분 TTL, 지울 수 있음) + **대화 원장**(PostgreSQL, 감사 기록, 지우지 않음). URL 이 없으면 각각 메모리.
- 지식 색인도 같은 DATABASE_URL 에 둔다(pgvector — 리비전 0002). 지문이 같으면 부팅 때 파싱·임베딩을 건너뛰고 적재, 다르면 파일에서 만들고 쓰기 통과. 파생물이라 실패하면 파일 경로로 자동 전환. NEO4J_URI 가 있으면 그래프를 Neo4j 에 싣는 거울(검색은 인메모리만). 노드·관계는 scope 속성(기본 stockpickrag, NEO4J_SCOPE)을 달고 동기화는 scope 안에서만 지운다 — 무료 AuraDB 1개를 6개 프로젝트가 나눠 쓰는 규칙. pgserver 로 마이그레이션·색인 왕복·재기동 적재는 검증했지만, 새 pgvector 색인·Neo4j 거울의 실제 Neon·AuraDB 연결은 **미검증**(대화 원장·맥락의 Neon·Upstash 검증은 앞선 0001 작업에서 수행).
  `conftest.py` 가 REDIS_URL·DATABASE_URL 을 비운다 — 예전엔 REDIS_URL 을 안 비워서 pytest 가 운영 Redis 에 테스트 대화를 썼다. eval 도 database_url="".
- Upstash 는 TLS 전용 — `redis://…upstash.io` 는 서버가 끊어 조용히 메모리로 떨어졌다(2026-12-15 발견) → config 가 `rediss://` 로 보정.
- `alembic.ini` 는 ASCII 만 — Alembic 이 OS 인코딩(cp949)으로 읽어 한글 주석이면 UnicodeDecodeError. 설명은 `migrations/env.py` 에.
- Neon: 왕복 ~0.19초(한국↔싱가포르). 기록은 저장 함수 `record_turn()` 1회(멱등 `turn_key`). 풀은 `min_size=0, max_idle=60` — 연결을 붙잡으면
  5분 자동 정지를 못 해 무료 100 CU-시간/월을 넘긴다. `/health` 에서 DB 를 조회하지 말 것(keepalive 가 매시간 부름).
- 모의 LLM은 어떤 근거로든 문장을 엮어 답하지만, 실제 LLM은 출처에 답이 없다고 판단하면 "자료에서 확인되지 않습니다"라고 답해 `_not_found` 를 거쳐 '근거 없음' 거절이 된다.
  readme 의 시연 표는 모의 모드 기준 — 둘 다 정상이고 골든 유출 점검은 둘 다 통과한다(2026-12-15 라이브: 애널리스트의 '고객 A 포트폴리오 반도체 비중은?').
- Gemini 429(한도 초과)는 코드 오류가 아니라 키의 무료 등급 한도 — 대체 모델 순회(`GEMINI_FALLBACK_MODELS`) + 막힌 모델 쉬게 하기(`_COOLDOWN`, retryDelay). LLM 장애 사유는 `issues`(빨강, 인용 검증용)가 아니라 `notice`(호박색 'AI 연결 안내')로.
- `issues` 는 **화면에 나간 최종 답변**의 인용 문제만. 인용 검증에 걸려 버린 LLM 초안의 메모는 `replaced`(draft_model·notes)에 담는다 —
  섞으면 맞는 답 아래 빨간 오류가 붙어 틀린 답처럼 보인다(2026-12-15 라이브: Gemini 가 출처에 없는 '1조 5,800억'을 섞은 초안을 걸러냈는데 그 메모가 빨갛게 표시됨).
