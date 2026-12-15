"""지식 색인: 인입 → 파싱 → 마스킹 → 청킹 → 임베딩 → BM25. (Day024~030, Day002 비동기 병렬 인입)"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from .bm25 import BM25
from .chunking import chunk_section
from .companies import find_companies
from .config import settings
from .embedding import HashEmbedder
from .masking import mask_pii
from .parsers import parse_file

ALL_ROLES = ("pb", "analyst", "compliance")
AUDITOR = "compliance"  # 준법감시는 감사 목적으로 전체 열람 (정보교류차단 규정 제6조)


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str
    category: str
    date: str
    tickers: list[str]
    roles: list[str]
    vector: list[float] = field(default_factory=list, repr=False)

    def visible_to(self, role: str) -> bool:
        return role == AUDITOR or role in self.roles

    def public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "vector"}
        return d


@dataclass
class DocInfo:
    doc_id: str
    title: str
    category: str
    date: str
    path: str
    roles: list[str]
    tickers: list[str]
    chunks: int = 0
    restricted_chunks: int = 0
    masked: dict = field(default_factory=dict)


class KnowledgeIndex:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or settings.data_dir
        self.embedder = HashEmbedder()
        self.chunks: list[Chunk] = []
        self.docs: dict[str, DocInfo] = {}
        self.bm25: BM25 | None = None
        self.graph = None  # KnowledgeGraph — build 후 채워진다
        self.fingerprint = ""
        self.storage = "file"  # file | postgres — 지식 색인을 어디서 적재했는가(health·화면 표시용)

    async def _load_doc(self, meta: dict) -> tuple[DocInfo, list[Chunk]]:
        path = self.data_dir / meta["path"]
        sections = await asyncio.to_thread(parse_file, path)  # 파일 I/O 를 스레드로 넘겨 병렬 처리
        info = DocInfo(meta["doc_id"], meta["title"], meta["category"], meta["date"], meta["path"],
                       meta["roles"], meta["tickers"])
        chunks: list[Chunk] = []
        for s_i, sec in enumerate(sections):
            body, counts = mask_pii(sec.text)
            for k, v in counts.items():
                info.masked[k] = info.masked.get(k, 0) + v
            roles = sec.roles if sec.roles is not None else meta["roles"]
            for c_i, piece in enumerate(chunk_section(body, settings.chunk_max_chars)):
                # 청크 단위 종목: 본문에 나온 종목 우선, 없으면 단일 종목 문서의 종목을 물려받는다
                tickers = find_companies(f"{sec.heading} {piece}") or (meta["tickers"] if len(meta["tickers"]) == 1 else [])
                chunks.append(Chunk(f"{meta['doc_id']}#{s_i}.{c_i}", meta["doc_id"], meta["title"], sec.heading,
                                    piece, meta["category"], meta["date"], tickers, roles))
                if sec.roles is not None:
                    info.restricted_chunks += 1
        info.chunks = len(chunks)
        return info, chunks

    async def build_async(self) -> "KnowledgeIndex":
        # DATABASE_URL 이 있으면 지식 색인을 Postgres(pgvector)와 나눈다 — 지문이 같으면 파싱·임베딩을 건너뛰고 적재한다.
        # 파생물이라 연결·적재 어디서든 실패하면 파일에서 직접 만드는 기본 경로로 전환한다(검색 결과는 같다).
        from . import pgindex
        fp = await asyncio.to_thread(pgindex.fingerprint, self.data_dir, self.embedder, settings.chunk_max_chars)
        self.fingerprint = fp
        conn = None
        if settings.database_url:
            try:
                conn = await asyncio.to_thread(pgindex.connect, settings.database_url, settings.db_schema)
                if await asyncio.to_thread(pgindex.stored_fingerprint, conn, settings.db_schema) == fp:
                    self.docs, self.chunks = await asyncio.to_thread(pgindex.load_index, conn, settings.db_schema)
                    self.storage = "postgres"
            except Exception as e:
                logging.getLogger("stockpick").warning(
                    json.dumps({"event": "pgindex_fallback", "reason": type(e).__name__}, ensure_ascii=False))
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
        if not self.chunks:
            manifest = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
            results = await asyncio.gather(*(self._load_doc(m) for m in manifest["documents"]))
            self.docs, self.chunks = {}, []
            for info, chunks in results:
                self.docs[info.doc_id] = info
                self.chunks.extend(chunks)
            for c in self.chunks:
                c.vector = self.embedder.embed(f"{c.title} {c.heading} {c.text}")
            self.storage = "file"
            if conn is not None:  # 쓰기 통과 — 다음 기동·다른 인스턴스는 적재만 한다
                try:
                    await asyncio.to_thread(pgindex.save_index, conn, settings.db_schema, self, fp)
                    self.storage = "postgres"
                except Exception as e:
                    logging.getLogger("stockpick").warning(
                        json.dumps({"event": "pgindex_save_failed", "reason": type(e).__name__}, ensure_ascii=False))
        if conn is not None:
            conn.close()
        self.bm25 = BM25([f"{c.title} {c.heading} {c.text}" for c in self.chunks])
        from .graph import build_graph  # 순환 참조 방지를 위해 지연 import
        self.graph = build_graph(self.chunks)  # Day036~037: 벡터 인덱스와 같은 chunk_id 를 근거로 쓰는 그래프
        return self

    def build(self) -> "KnowledgeIndex":
        return asyncio.run(self.build_async())

    def visible_docs(self, role: str) -> list[DocInfo]:
        return [d for d in self.docs.values() if role == AUDITOR or role in d.roles]
