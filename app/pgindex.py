"""지식 색인의 PostgreSQL(pgvector) 저장소. (Day014 PostgreSQL+pgvector, Day020 Alembic)

data/raw 문서를 파싱·마스킹·청킹·임베딩한 결과는 '지문(fingerprint)'이 같은 한 그대로 다시 쓸 수 있는 파생물이다.
DATABASE_URL 이 설정되어 있으면

- 부팅 때 지문이 같으면: 파일 파싱·OCR·임베딩을 건너뛰고 Postgres 에서 적재한다(빠른 기동, 인스턴스 간 공유)
- 다르거나 비어 있으면: 파일에서 만든 뒤 Postgres 에 덮어쓴다(쓰기 통과, write-through)

원장(ledger)과 달리 파생물이라 Postgres 에 장애가 있어도 파일에서 다시 만들면 그만이다 — 그래서 연결·적재
어디서든 실패하면 조용히 파일 경로로 전환한다. 검색은 어느 경로든 같은 인메모리 하이브리드라 결과가 같다.
테이블은 대화 원장과 같은 전용 스키마(DB_SCHEMA)에 둔다 — Alembic 리비전 0002 가 만든다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("stockpick")

INDEX_FORMAT_VERSION = "1"  # 파서·마스킹·청킹 규칙이 바뀌면 올린다 — 저장된 색인을 무효화한다


def fingerprint(data_dir: Path, embedder, chunk_max_chars: int) -> str:
    """원천 데이터와 색인 규칙의 해시. 파일이 하나라도 바뀌면 값이 달라진다."""
    h = hashlib.sha256()
    h.update(INDEX_FORMAT_VERSION.encode())
    h.update(embedder.name.encode())
    h.update(str(chunk_max_chars).encode())
    h.update((data_dir / "manifest.json").read_bytes())
    for p in sorted((data_dir / "raw").rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(data_dir / "raw")).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def connect(url: str, schema: str):
    """부팅용 단기 연결. 마이그레이션까지 확인해 테이블이 있다는 것을 보장한다. 실패하면 예외."""
    import psycopg
    from .db import migrate
    migrate(url, schema)  # 멱등 — 원장과 동시에 기동해도 advisory lock 이 한 번만 돌게 한다
    conn = psycopg.connect(url, connect_timeout=10, autocommit=True, prepare_threshold=None)
    conn.execute("SELECT 1")
    return conn


def _vector_type(conn, schema: str) -> str:
    row = conn.execute(f'SELECT value FROM "{schema}".index_meta WHERE key = %s', ("vector_type",)).fetchone()
    return row[0] if row else "double precision[]"


def vec_literal(vec: list[float], vtype: str) -> str:
    """벡터를 SQL 입력 문자열로 — pgvector 는 '[...]', 배열은 '{...}'. repr 은 왕복 정확하다."""
    body = ",".join(repr(x) for x in vec)
    return f"[{body}]" if vtype.startswith("vector") else "{" + body + "}"


def vec_out(val) -> list[float]:
    """pgvector 는 문자열로, double precision[] 은 리스트로 돌아온다 — 둘 다 list[float] 로 통일."""
    if val is None:
        return []
    if isinstance(val, str):
        return [float(x) for x in val.strip("[]{}").split(",") if x.strip()]
    return [float(x) for x in val]


def stored_fingerprint(conn, schema: str) -> str | None:
    try:
        row = conn.execute(f'SELECT value FROM "{schema}".index_meta WHERE key = %s', ("fingerprint",)).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def save_index(conn, schema: str, index, fp: str) -> None:
    """색인 전체를 한 트랜잭션으로 교체한다. 지문이 다르면 전부 다시 만든 것이므로 부분 갱신은 없다."""
    from .db import valid_schema
    s = f'"{valid_schema(schema)}"'
    vtype = _vector_type(conn, schema)
    cast = f"CAST(%s AS {vtype})"
    t = time.perf_counter()
    with conn.transaction():
        conn.execute(f"TRUNCATE {s}.chunks, {s}.documents")
        for d in index.docs.values():
            conn.execute(
                f"INSERT INTO {s}.documents(doc_id, title, category, date, path, roles, tickers, chunks, restricted_chunks, masked)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (d.doc_id, d.title, d.category, d.date, d.path, json.dumps(d.roles, ensure_ascii=False),
                 json.dumps(d.tickers, ensure_ascii=False), d.chunks, d.restricted_chunks, json.dumps(d.masked, ensure_ascii=False)))
        sql = (f"INSERT INTO {s}.chunks(chunk_id, seq, doc_id, title, heading, text, category, date, tickers, roles, embedding)"
               " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s," + cast + ")")
        for i, c in enumerate(index.chunks):
            conn.execute(sql, (c.chunk_id, i, c.doc_id, c.title, c.heading, c.text, c.category, c.date,
                               json.dumps(c.tickers, ensure_ascii=False), json.dumps(c.roles, ensure_ascii=False),
                               vec_literal(c.vector, vtype)))
        conn.execute(f"INSERT INTO {s}.index_meta(key, value) VALUES ('fingerprint', %s) "
                     "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (fp,))
    log.info(json.dumps({"event": "index_saved", "backend": "postgres", "chunks": len(index.chunks),
                         "ms": round((time.perf_counter() - t) * 1000)}))


def load_index(conn, schema: str) -> tuple[dict, list]:
    """Postgres 에 적재된 문서·청크를 seq 순으로 읽어 인메모리 객체로 만든다."""
    from .db import valid_schema
    from .index import Chunk, DocInfo
    s = f'"{valid_schema(schema)}"'
    docs: dict[str, DocInfo] = {}
    for r in conn.execute(f"SELECT doc_id, title, category, date, path, roles, tickers, chunks, restricted_chunks, masked"
                          f" FROM {s}.documents ORDER BY doc_id").fetchall():
        info = DocInfo(r[0], r[1], r[2], r[3], r[4], list(r[5]), list(r[6]))
        info.chunks, info.restricted_chunks, info.masked = r[7], r[8], dict(r[9])
        docs[r[0]] = info
    chunks: list[Chunk] = []
    for r in conn.execute(f"SELECT chunk_id, doc_id, title, heading, text, category, date, tickers, roles, embedding"
                          f" FROM {s}.chunks ORDER BY seq").fetchall():
        c = Chunk(r[0], r[1], r[2], r[3], r[4], r[5], r[6], list(r[7]), list(r[8]))
        c.vector = vec_out(r[9])
        chunks.append(c)
    return docs, chunks
