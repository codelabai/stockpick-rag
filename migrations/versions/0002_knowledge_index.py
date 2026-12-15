"""지식 색인: 문서(documents) + 청크(chunks, 임베딩) + 색인 메타(index_meta)

data/raw 파일에서 언제든 다시 만들 수 있는 파생물이지만, 만들어 두면
- 부팅 때 지문(fingerprint)이 같으면 파싱·마스킹·임베딩을 건너뛰고 여기서 적재한다(빠른 기동, 인스턴스 간 공유)
- pgvector 열에서 SQL 로 직접 유사도를 재는 실습이 가능하다 (Day014 PostgreSQL+pgvector)

벡터 열은 pgvector 확장을 켤 수 있으면 vector(768), 없으면(권한 부족·미지원) double precision[] 로 만든다.
실패한 CREATE EXTENSION 은 트랜잭션을 중단시키므로 SAVEPOINT 로 감싼다.
검색은 어느 형태든 같은 인메모리 하이브리드라 결과가 같다 — 열 형태는 저장·SQL 실습용이다.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"

DIM = 768  # HashEmbedder 기본 차원 — embed() 결과 길이와 반드시 같아야 한다


def _vector_type() -> str:
    conn = op.get_bind()
    conn.execute(sa.text("SAVEPOINT sp_vector_ext"))
    try:
        conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(sa.text("RELEASE SAVEPOINT sp_vector_ext"))
        return f"vector({DIM})"
    except Exception:
        conn.execute(sa.text("ROLLBACK TO SAVEPOINT sp_vector_ext"))
        return "double precision[]"


def upgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    vtype = _vector_type()
    op.create_table(
        "documents",
        sa.Column("doc_id", sa.String(120), primary_key=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("date", sa.String(20), nullable=False),
        sa.Column("path", sa.Text, nullable=False),
        sa.Column("roles", postgresql.JSONB, nullable=False),
        sa.Column("tickers", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("chunks", sa.Integer, nullable=False, server_default="0"),
        sa.Column("restricted_chunks", sa.Integer, nullable=False, server_default="0"),
        sa.Column("masked", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        schema=schema)
    # embedding 은 Alembic 타입으로 표현할 수 없어 DDL 을 직접 낸다(확장 유무에 따라 형이 달라지므로)
    op.execute(
        f'CREATE TABLE "{schema}".chunks ('
        " chunk_id TEXT PRIMARY KEY,"
        " seq INTEGER NOT NULL,"
        f" doc_id TEXT NOT NULL REFERENCES \"{schema}\".documents(doc_id) ON DELETE CASCADE,"
        " title TEXT NOT NULL, heading TEXT NOT NULL, text TEXT NOT NULL,"
        " category TEXT NOT NULL, date TEXT NOT NULL,"
        " tickers JSONB NOT NULL DEFAULT '[]'::jsonb, roles JSONB NOT NULL,"
        f" embedding {vtype} NOT NULL)")
    op.execute(f'CREATE INDEX ix_chunks_doc_seq ON "{schema}".chunks(doc_id, seq)')
    op.create_table(
        "index_meta",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
        schema=schema)
    op.execute(
        f'INSERT INTO "{schema}".index_meta(key, value) VALUES (:k, :v) ON CONFLICT (key) DO NOTHING'
        .replace(":k", "'vector_type'").replace(":v", f"'{vtype}'"))


def downgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    op.drop_table("chunks", schema=schema)
    op.drop_table("documents", schema=schema)
    op.drop_table("index_meta", schema=schema)
