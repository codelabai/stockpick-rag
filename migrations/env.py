r"""Alembic 실행 환경. CLI(`alembic upgrade head`)와 API 기동 시 자동 적용(app.db.migrate) 둘 다 이 파일을 거친다. (Day020)

    .venv\Scripts\alembic upgrade head          적용 (API 서버도 기동할 때 자동으로 head 까지 올린다)
    .venv\Scripts\alembic current               현재 리비전
    .venv\Scripts\alembic upgrade head --sql    DB 접속 없이 적용할 SQL 만 출력(DBA 검토용)

- DB 주소는 alembic.ini 가 아니라 DATABASE_URL(.env · Streamlit Secrets)에서 읽는다.
  alembic.ini 는 ASCII 로만 쓴다 — Alembic 이 OS 기본 인코딩(한글 Windows 는 cp949)으로 읽어 한글 주석이 있으면 깨진다.

- 모든 테이블은 전용 스키마(DB_SCHEMA, 기본 stockpick_rag)에 만든다 — 무료 Neon DB 하나를 여러 앱이 나눠 써도 섞이지 않는다.
- 여러 프로세스가 동시에 기동해도 마이그레이션이 한 번만 돌도록 advisory lock 을 잡는다.
- Neon 풀러(PgBouncer, 트랜잭션 모드)에서는 서버측 prepared statement 가 깨질 수 있어 끈다(prepare_threshold=None).
"""
from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.config import settings
from app.db import sa_url, valid_schema

config = context.config
embedded = config.attributes.get("embedded", False)  # API 기동 중이면 앱 로깅 설정을 덮지 않는다
if config.config_file_name and not embedded:
    fileConfig(config.config_file_name)

URL = config.attributes.get("url") or settings.database_url
SCHEMA = valid_schema(config.attributes.get("schema") or settings.db_schema)


def run_offline() -> None:
    """--sql: DB 에 접속하지 않고 적용할 SQL 만 출력한다(DBA 검토용)."""
    context.configure(url=sa_url(URL or "postgresql://localhost/preview"), literal_binds=True,
                      version_table_schema=SCHEMA, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        context.run_migrations()


def run_online() -> None:
    if not URL:
        raise SystemExit("DATABASE_URL 이 비어 있습니다 — .env 또는 Streamlit Secrets 에 넣으세요.")
    engine = create_engine(sa_url(URL), poolclass=pool.NullPool,
                           connect_args={"prepare_threshold": None, "connect_timeout": 15})
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('stockpick_rag:migrate'))"))
            conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            context.configure(connection=conn, version_table_schema=SCHEMA)
            context.run_migrations()
            config.attributes["revision"] = context.get_context().get_current_revision()  # 연결을 다시 열지 않고 보고


run_offline() if context.is_offline_mode() else run_online()
