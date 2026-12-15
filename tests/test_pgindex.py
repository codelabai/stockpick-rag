"""지식 색인의 PostgreSQL(pgvector) 저장소와 Neo4j 거울. (Day014, Day018~019, Day036)

메모리·파일 경로는 항상 돈다. 실제 PostgreSQL 은 주소를 줄 때만 돈다(없으면 skip):
  TEST_DATABASE_URL=postgresql://...  → 매번 새 스키마(sr_test_xxxx)를 만들고 끝나면 통째로 지운다
"""
import os
import uuid

import pytest

from app import neo4jstore, pgindex
from app.config import settings
from app.index import KnowledgeIndex

DEAD_PG = "postgresql://nobody@127.0.0.1:1/none"   # 1번 포트 — 즉시 거절돼 테스트가 느려지지 않는다


# ---------------------------------------------------------------- 지문
def test_fingerprint_is_deterministic():
    idx = KnowledgeIndex()
    fp1 = pgindex.fingerprint(idx.data_dir, idx.embedder, settings.chunk_max_chars)
    fp2 = pgindex.fingerprint(idx.data_dir, idx.embedder, settings.chunk_max_chars)
    assert fp1 == fp2 and len(fp1) == 64


def test_fingerprint_changes_with_rules():
    idx = KnowledgeIndex()
    fp1 = pgindex.fingerprint(idx.data_dir, idx.embedder, settings.chunk_max_chars)
    fp2 = pgindex.fingerprint(idx.data_dir, idx.embedder, settings.chunk_max_chars + 1)
    assert fp1 != fp2


def test_vec_literal_roundtrip():
    vec = [0.1, -0.25, 1.0, 0.0]
    for vtype in ("vector(768)", "double precision[]"):
        lit = pgindex.vec_literal(vec, vtype)
        assert pgindex.vec_out(lit) == pytest.approx(vec)


# ---------------------------------------------------------------- 파일 대체 경로 (실제 DB 없이 항상 동작)
def test_build_falls_back_to_files_when_postgres_unreachable():
    original = settings.database_url
    object.__setattr__(settings, "database_url", DEAD_PG)
    try:
        idx = KnowledgeIndex().build()
        assert idx.storage == "file" and len(idx.chunks) > 0 and idx.graph is not None
    finally:
        object.__setattr__(settings, "database_url", original)


def test_neo4j_connect_returns_none_when_unreachable():
    assert neo4jstore.connect_neo4j("", "", "") is None
    assert neo4jstore.connect_neo4j("bolt://127.0.0.1:1", "neo4j", "x", timeout=1.0) is None


# ---------------------------------------------------------------- 실제 PostgreSQL (TEST_DATABASE_URL 이 있을 때만)
PG_URL = os.getenv("TEST_DATABASE_URL", "").strip()


@pytest.fixture()
def pg_schema():
    if not PG_URL:
        pytest.skip("TEST_DATABASE_URL 이 없습니다 — pgserver 로 띄운 주소를 넣으면 실제 왕복을 검사합니다")
    schema = "sr_test_" + uuid.uuid4().hex[:8]
    yield schema
    import psycopg
    try:
        conn = psycopg.connect(PG_URL, autocommit=True, prepare_threshold=None)
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        conn.close()
    except Exception:
        pass


def test_pgindex_roundtrip(pg_schema):
    idx = KnowledgeIndex().build()  # 파일에서 한 번 만든다(저장할 원본)
    conn = pgindex.connect(PG_URL, pg_schema)
    try:
        fp = pgindex.fingerprint(idx.data_dir, idx.embedder, settings.chunk_max_chars)
        assert pgindex.stored_fingerprint(conn, pg_schema) is None
        pgindex.save_index(conn, pg_schema, idx, fp)
        assert pgindex.stored_fingerprint(conn, pg_schema) == fp
        docs, chunks = pgindex.load_index(conn, pg_schema)
        assert len(chunks) == len(idx.chunks) and len(docs) == len(idx.docs)
        a, b = idx.chunks[0], chunks[0]
        assert (a.chunk_id, a.title, a.heading, a.text, a.roles, a.tickers) == (b.chunk_id, b.title, b.heading, b.text, b.roles, b.tickers)
        assert b.vector == pytest.approx(a.vector, abs=1e-6)  # pgvector 는 fp32 — 끝자리만 다를 수 있다
        d = docs[idx.chunks[0].doc_id]
        assert d.title and d.roles and isinstance(d.masked, dict)
        # 벡터 열 형태가 기록됐는지 — pgvector 확장이 있으면 vector(768), 없으면 배열
        vt = conn.execute(f'SELECT value FROM "{pg_schema}".index_meta WHERE key=%s', ("vector_type",)).fetchone()
        assert vt and vt[0] in ("vector(768)", "double precision[]")
    finally:
        conn.close()


def test_pgindex_boot_reuses_stored_index(pg_schema):
    """같은 지문이면 두 번째 기동은 파싱·임베딩을 건너뛰고 Postgres 에서 적재한다."""
    original_url, original_schema = settings.database_url, settings.db_schema
    object.__setattr__(settings, "database_url", PG_URL)
    object.__setattr__(settings, "db_schema", pg_schema)
    try:
        first = KnowledgeIndex().build()
        assert first.storage == "postgres"          # 첫 기동 — 파일에서 만들어 저장(쓰기 통과)
        second = KnowledgeIndex().build()
        assert second.storage == "postgres"         # 둘째 기동 — 지문이 같아 적재만
        assert len(second.chunks) == len(first.chunks)
        assert [c.chunk_id for c in second.chunks] == [c.chunk_id for c in first.chunks]
    finally:
        object.__setattr__(settings, "database_url", original_url)
        object.__setattr__(settings, "db_schema", original_schema)

# ---------------------------------------------------------------- Neo4j 거울 동기화 (가짜 드라이버)
class _FakeResult:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def single(self):
        return self._rows[0] if self._rows else None


class _SyncSession:
    def __init__(self, fp=None):
        self.fp = fp
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, text, params=None, **kw):
        return _FakeResult([{"fp": self.fp}] if self.fp else [])

    def execute_write(self, work):
        class Tx:
            def run(tx_self, text, **kw):
                self.calls.append((text, kw))
                return _FakeResult()
        work(Tx())


class _SyncDriver:
    def __init__(self, fp=None):
        self.session_obj = _SyncSession(fp)

    def session(self):
        return self.session_obj


def test_neo4j_sync_is_scoped_to_project():
    idx = KnowledgeIndex().build()
    driver = _SyncDriver()
    assert neo4jstore.sync_graph(driver, idx.graph, "fp-test") == "synced"
    calls = driver.session_obj.calls
    # 삭제는 자기 scope 안에서만 — 공유 AuraDB 의 다른 프로젝트 그래프를 지우지 않는다
    assert calls[0][0] == "MATCH ()-[r]->() WHERE r.scope = $scope DELETE r"
    assert calls[1][0] == "MATCH (n) WHERE n.scope = $scope DELETE n"
    assert not any("DETACH DELETE" in c[0] for c in calls)
    assert all(kw.get("scope") == "stockpickrag" for _, kw in calls)      # 모든 질의에 scope 매개변수
    nodes = [c for c in calls if "MERGE (n:" in c[0]]
    rels = [c for c in calls if "MERGE (a)-[x:" in c[0]]
    assert nodes and rels
    assert any("_StockpickMeta" in c[0] for c in calls)


def test_neo4j_sync_skips_when_fingerprint_current():
    idx = KnowledgeIndex().build()
    driver = _SyncDriver(fp="fp-same")
    assert neo4jstore.sync_graph(driver, idx.graph, "fp-same") == "current"
    assert driver.session_obj.calls == []

