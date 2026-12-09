"""FastAPI 백엔드. (Day006 구조, Day007 DI·Pydantic, Day008 SSE 스트리밍, Day010 Rate limit·구조화 로깅)

실행: uvicorn app.main:app --reload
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
from pydantic import BaseModel, Field

from .auth import ROLE_LABEL, User, authenticate, create_token, current_user
from .config import ROOT, settings
from .index import KnowledgeIndex
from .rag import RagService
from .retriever import search

log = logging.getLogger("stockpick")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


class State:
    service: RagService | None = None


state = State()


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = time.perf_counter()
    index = await KnowledgeIndex().build_async()
    state.service = RagService(index)
    log.info(json.dumps({"event": "index_ready", "chunks": len(index.chunks),
                         "ms": round((time.perf_counter() - t) * 1000)}, ensure_ascii=False))
    yield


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


# ---------- 의존성 ----------
_hits: dict[str, deque] = defaultdict(deque)


def rate_limit(user: User = Depends(current_user)) -> User:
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
class LoginIn(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=4, max_length=100)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500, examples=["한빛반도체 실적 개선 요인은?"])


# ---------- 엔드포인트 ----------
@app.get("/health")
def health():
    s = state.service
    return {"status": "ok" if s else "starting", "chunks": len(s.index.chunks) if s else 0,
            "model": s.llm.name if s else None, "memory": s.store.backend if s else None,
            "embedder": s.index.embedder.name if s else None}


@app.post("/auth/login")
def login(body: LoginIn):
    user = authenticate(body.username, body.password)
    if not user:
        raise HTTPException(401, "아이디 또는 비밀번호가 올바르지 않습니다")
    return {"access_token": create_token(user), "token_type": "bearer",
            "user": {**user.__dict__, "role_label": ROLE_LABEL[user.role]}}


@app.get("/me")
def me(user: User = Depends(current_user)):
    return {**user.__dict__, "role_label": ROLE_LABEL[user.role]}


@app.get("/documents")
def documents(user: User = Depends(current_user), s: RagService = Depends(svc)):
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
def history(user: User = Depends(current_user), s: RagService = Depends(svc)):
    return {"turns": s.store.get(user.username)}


@app.delete("/history")
def clear_history(user: User = Depends(current_user), s: RagService = Depends(svc)):
    s.store.clear(user.username)
    return {"cleared": True}


@app.get("/eval/report")
def eval_report(user: User = Depends(current_user)):
    p: Path = ROOT / "eval" / "report.json"
    if not p.exists():
        raise HTTPException(404, "평가 리포트가 없습니다. python -m eval.run_eval 을 먼저 실행하세요")
    return json.loads(p.read_text(encoding="utf-8"))
