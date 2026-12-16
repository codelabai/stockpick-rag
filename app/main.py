"""FastAPI 백엔드 — OAuth 리소스 서버. (Day006 구조, Day008 SSE, Day010 Rate limit, Day011 PRM, Day016 step-up)

토큰 발급은 인가 서버(app.aserver, :8001)가 담당하고, 이 서버는 공개키로 검증만 한다.
실행: uvicorn app.main:app --reload  (인가 서버도 함께 필요: uvicorn app.aserver:app --port 8001)
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import authlog
from .auth import ROLE_LABEL, TokenError, User, verify
from .buildsig import code_hash
from .config import ROOT, settings
from .index import KnowledgeIndex
from .memory import ConversationStore
from .rag import RagService
from .retriever import search

log = logging.getLogger("stockpick")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


class State:
    service: RagService | None = None
    neo4j: str = "off"           # off | neo4j — GraphRAG 거울 연결 여부(기동 시점에 정해진다)
    neo4j_driver = None


state = State()


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = time.perf_counter()
    # 색인과 대화 기록 저장소(DB 마이그레이션·Neon 콜드스타트 수 초)를 동시에 준비한다
    index, store = await asyncio.gather(KnowledgeIndex().build_async(), asyncio.to_thread(ConversationStore))
    state.service = RagService(index, store=store)
    # GraphRAG 그래프를 Neo4j 에 싣는다(설정된 경우) — 검색은 인메모리만 쓰고, Neo4j 는 탐색·실습용 거울이다
    state.neo4j = "off"
    if settings.neo4j_uri:
        from . import neo4jstore
        driver = await asyncio.to_thread(neo4jstore.connect_neo4j, settings.neo4j_uri, settings.neo4j_username, settings.neo4j_password)
        if driver is not None:
            try:
                await asyncio.to_thread(neo4jstore.sync_graph, driver, index.graph, index.fingerprint, settings.neo4j_scope)
                state.neo4j = "neo4j"
                state.neo4j_driver = driver
            except Exception as e:
                log.warning(json.dumps({"event": "neo4j_sync_failed", "reason": type(e).__name__}, ensure_ascii=False))
                driver.close()
    log.info(json.dumps({"event": "index_ready", "chunks": len(index.chunks), "storage": store.backend,
                         "index_storage": index.storage, "neo4j": state.neo4j,
                         "ms": round((time.perf_counter() - t) * 1000)}, ensure_ascii=False))
    yield
    store.close()
    if getattr(state, "neo4j_driver", None) is not None:
        state.neo4j_driver.close()


app = FastAPI(title="stockpick-rag API", version="1.0.0", lifespan=lifespan,
              description="한빛증권 PB 직원용 리서치 지식 챗봇 API")


@app.middleware("http")
async def access_log(request: Request, call_next):
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    log.info(json.dumps({"event": "http", "rid": rid, "method": request.method, "path": request.url.path,
                         "status": response.status_code, "ms": round((time.perf_counter() - t) * 1000, 1)}))
    return response


# ---------- 인가: OAuth 챌린지와 scope 검사 ----------
PRM_PATH = "/.well-known/oauth-protected-resource"
SCOPES_SUPPORTED = ["research:read", "draft:read", "audit:read"]


def prm_document(base: str) -> dict:
    """RFC 9728 Protected Resource Metadata (Day011). 클라이언트는 이 문서에서 인가 서버를 자동 발견한다."""
    return {"resource": settings.resource_uri, "authorization_servers": [settings.as_url],
            "scopes_supported": SCOPES_SUPPORTED, "bearer_methods_supported": ["header"],
            "resource_name": "한빛증권 리서치 지식 API"}


def oauth_challenge(e: TokenError, prm_url: str) -> HTTPException:
    """검증 실패를 OAuth 챌린지 응답으로 바꾼다. (Day011 WWW-Authenticate, Day016 insufficient_scope)

    - 401 invalid_token: 토큰 자체의 문제 — 클라이언트는 인가 서버부터 다시 찾는다
    - 403 insufficient_scope: 토큰은 정상, 권한 부족 — 필요한 scope 를 힌트로 실어 보낸다(step-up)
    """
    parts = [f'resource_metadata="{prm_url}"', f'error="{e.error}"']
    if e.status == 403 and e.scope:
        parts.append(f'scope="{e.scope}"')
    return HTTPException(e.status, {"error": e.error, "error_description": e.desc},
                         headers={"WWW-Authenticate": "Bearer " + ", ".join(parts)})


bearer = HTTPBearer(auto_error=False)


def require(scopes: set[str]):
    """scope 를 요구하는 의존성을 만든다. 토큰 검증(verify)이 사용자 객체를 돌려준다."""

    def dep(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
        prm_url = str(request.base_url).rstrip("/") + PRM_PATH
        if cred is None:
            raise oauth_challenge(TokenError("invalid_token", "Bearer 토큰이 필요합니다"), prm_url)
        try:
            return verify(cred.credentials, scopes)
        except TokenError as e:
            raise oauth_challenge(e, prm_url) from e

    return dep


# ---------- 의존성 ----------
_hits: dict[str, deque] = defaultdict(deque)


def rate_limit(user: User = Depends(require({"research:read"}))) -> User:
    """사용자별 1분 슬라이딩 윈도 제한. 초과하면 429."""
    now, q = time.time(), _hits[user.username]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= settings.rate_limit_per_min:
        raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도하세요", headers={"Retry-After": "60"})
    q.append(now)
    return user


def svc() -> RagService:
    if state.service is None:
        raise HTTPException(503, "색인을 준비 중입니다")
    return state.service


# ---------- 스키마 ----------
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500, examples=["한빛반도체 실적 개선 요인은?"])


# ---------- 엔드포인트 ----------
BUILD = code_hash()  # 기동 시점의 코드 해시 — 요청 때마다 다시 계산하면 옛 프로세스도 새 해시를 보고해 좀비 판별이 무력해진다


@app.get("/health")
def health():
    s = state.service
    return {"status": "ok" if s else "starting", "chunks": len(s.index.chunks) if s else 0,
            "model": s.llm.name if s else None, "memory": s.store.backend if s else None,
            "storage": s.store.storage() if s else None,  # DB 를 깨우지 않는다 — 기동 때 정한 상태만 보고
            "index_storage": s.index.storage if s else None, "neo4j": state.neo4j,
            "embedder": s.index.embedder.name if s else None,
            "build": BUILD}


@app.get(PRM_PATH)
def protected_resource_metadata(request: Request):
    """PRM 문서 (Day011, RFC 9728). 토큰 없이도 읽을 수 있는 유일한 엔드포인트다."""
    return prm_document(str(request.base_url).rstrip("/"))


@app.get("/me")
def me(user: User = Depends(require({"research:read"}))):
    return {"username": user.username, "name": user.name, "role": user.role, "dept": user.dept,
            "scope": sorted(user.scope), "role_label": ROLE_LABEL[user.role]}


@app.get("/audit/conversations")
def audit_conversations(user: User = Depends(require({"audit:read"})), s: RagService = Depends(svc)):
    """준법감시 전용 감사 엔드포인트 (Day016 step-up 시연용).

    research:read 만 가진 토큰으로 오면 403 insufficient_scope 와 필요 scope 힌트를 돌려준다.
    클라이언트는 그 힌트로 더 넓은 scope 를 인가 서버에 요청(step-up)해 재시도할 수 있다.
    """
    return {"auditor": user.username, "activity": s.store.all_activity(), "storage": s.store.storage(),
            "index_storage": s.index.storage, "neo4j": state.neo4j,
            "auth": authlog.recent()}  # 로그인·권한 상승 기록(인가 서버가 남긴 파일)


@app.get("/documents")
def documents(user: User = Depends(require({"research:read"})), s: RagService = Depends(svc)):
    docs = s.index.visible_docs(user.role)
    out = []
    for d in docs:
        visible = [c for c in s.index.chunks if c.doc_id == d.doc_id and c.visible_to(user.role)]
        out.append({**d.__dict__, "visible_chunks": len(visible),
                    "preview": visible[1].text if len(visible) > 1 else (visible[0].text if visible else "")})
    return {"total_in_system": len(s.index.docs), "visible": len(out), "documents": out}


@app.post("/search")
def search_api(body: AskIn, user: User = Depends(rate_limit), s: RagService = Depends(svc)):
    r = search(s.index, body.question, user.role, k=settings.top_k)
    return {"allowed_chunks": r["allowed"], "before_rerank": r.get("before_rerank", []),
            "results": [h.to_dict() for h in r.get("candidates", [])]}


@app.post("/chat")
def chat(body: AskIn, user: User = Depends(rate_limit), s: RagService = Depends(svc)):
    return s.ask(body.question, user.username, user.role)


@app.post("/chat/stream")
async def chat_stream(body: AskIn, user: User = Depends(rate_limit), s: RagService = Depends(svc)):
    """SSE: meta(출처·검색 과정) → token(답변 조각) 여러 번 → done.

    인용 검증을 마친 답변만 내보내기 위해 답변을 먼저 완성하고 조각내어 흘려보낸다.
    """
    result = await asyncio.to_thread(s.ask, body.question, user.username, user.role)

    async def gen():
        meta = {k: v for k, v in result.items() if k != "answer"}
        yield f"event: meta\ndata: {json.dumps(meta, ensure_ascii=False)}\n\n"
        text = result["answer"]
        for i in range(0, len(text), 4):
            yield f"event: token\ndata: {json.dumps(text[i:i + 4], ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.012)
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/history")
def history(user: User = Depends(require({"research:read"})), s: RagService = Depends(svc)):
    return {"turns": s.store.get(user.username)}


@app.delete("/history")
def clear_history(user: User = Depends(require({"research:read"})), s: RagService = Depends(svc)):
    s.store.clear(user.username)
    return {"cleared": True}


@app.get("/eval/report")
def eval_report(user: User = Depends(require({"research:read"}))):
    p: Path = ROOT / "eval" / "report.json"
    if not p.exists():
        raise HTTPException(404, "평가 리포트가 없습니다. python -m eval.run_eval 을 먼저 실행하세요")
    return json.loads(p.read_text(encoding="utf-8"))
