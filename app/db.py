"""PostgreSQL 대화 원장(ledger) — 모든 질문·답변을 영구 보존하는 감사 기록. (Day014 PostgreSQL, Day020 Alembic, Day041 감사)

Redis·메모리의 '대화 맥락'은 멀티턴을 위한 최근 몇 턴짜리 단기 상태라 만료·삭제된다.
원장은 그와 달리 지우지 않는다 — 금융권은 직원의 AI 사용 기록을 감사·보존해야 하기 때문이다.

연결은 Neon 무료 등급에 맞췄다.
- min_size=0, max_idle=60초: 쉬는 연결을 1분 뒤 닫는다. 연결을 붙잡고 있으면 Neon 이 5분 무활동 자동 정지(scale to zero)를
  못 해서 월 100 CU-시간을 상시 소모하게 된다(0.25 CU × 24시간 × 30일 = 180 CU-시간 > 100).
- 기록은 저장 함수 record_turn() 한 번(왕복 1회). 끊긴 연결로 실패하면 한 번 다시 보낸다 — turn_key 멱등 키라 두 번 들어가지 않는다.
- prepare_threshold=None: Neon 풀러(PgBouncer 트랜잭션 모드)에서 서버측 prepared statement 오류를 막는다.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger("stockpick.db")

ROOT = Path(__file__).resolve().parent.parent
_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def valid_schema(name: str) -> str:
    """스키마 이름은 SQL 에 식별자로 들어가므로 소문자·숫자·밑줄만 허용한다(인젝션 방지)."""
    if not _SCHEMA_RE.match(name or ""):
        raise ValueError(f"DB_SCHEMA 는 소문자·숫자·밑줄만 쓸 수 있습니다: {name!r}")
    return name


def sa_url(url: str) -> str:
    """SQLAlchemy(Alembic)용 주소 — psycopg 3 드라이버를 쓰도록 스킴을 바꾼다. 앱 쿼리는 psycopg 를 직접 쓴다."""
    for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def migrate(url: str, schema: str) -> str:
    """Alembic 마이그레이션을 head 까지 적용하고 현재 리비전을 돌려준다. API 기동 시 한 번 부른다."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes.update(url=url, schema=valid_schema(schema), embedded=True)
    command.upgrade(cfg, "head")
    return cfg.attributes.get("revision") or "-"


class PostgresLedger:
    name = "postgres"
    durable = True

    def __init__(self, url: str, schema: str, ttl: int):
        from psycopg_pool import ConnectionPool

        self.ttl = float(ttl)
        self.s = f'"{valid_schema(schema)}"'
        self.revision = migrate(url, schema)
        self.pool = ConnectionPool(url, min_size=0, max_size=4, max_idle=60, timeout=15, open=True, name="stockpick-ledger",
                                   kwargs={"autocommit": True, "prepare_threshold": None, "connect_timeout": 15})

    def _run(self, sql: str, params: tuple = (), fetch: bool = True):
        """쿼리 1회. 풀에 남은 연결이 서버 쪽에서 끊겼으면(Neon 정지·네트워크) 새 연결로 한 번 다시 시도한다."""
        import psycopg
        for attempt in (1, 2):
            try:
                with self.pool.connection() as c:
                    cur = c.execute(sql, params)
                    return cur.fetchall() if fetch else None
            except psycopg.OperationalError as e:
                if attempt == 2:
                    raise
                log.info("postgres 연결 재시도: %s", e)

    def record(self, user: str, role: str, turn: dict) -> None:
        from psycopg.types.json import Jsonb
        self._run(f"SELECT {self.s}.record_turn(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                  (turn["turn_key"], user, role, self.ttl, turn["question"], turn.get("rewritten"), turn.get("answer") or "",
                   bool(turn.get("refused")), turn.get("refusal_type"), turn.get("model"), Jsonb(turn.get("cited") or []),
                   int(turn.get("issues") or 0), int(turn.get("pii_masked") or 0)))

    def recent(self, user: str, limit: int) -> list[dict]:
        """열린 세션의 최근 턴(오래된 것 → 최근). 무활동 TTL 을 넘긴 세션은 맥락으로 쓰지 않는다."""
        rows = self._run(
            f"SELECT t.question, t.rewritten, t.answer, t.refused, extract(epoch FROM t.created_at)::float8"
            f" FROM {self.s}.turns t JOIN {self.s}.conversations c ON c.id = t.conversation_id"
            " WHERE c.user_id = %s AND c.ended_at IS NULL"
            " AND (%s = 0 OR c.last_at >= clock_timestamp() - make_interval(secs => %s))"
            " ORDER BY t.id DESC LIMIT %s", (user, self.ttl, self.ttl, limit))
        return [{"question": q, "rewritten": rw, "answer": a, "refused": rf, "ts": ts} for q, rw, a, rf, ts in reversed(rows)]

    def end_session(self, user: str, reason: str) -> None:
        self._run(f"UPDATE {self.s}.conversations SET ended_at = clock_timestamp(), end_reason = %s"
                  " WHERE user_id = %s AND ended_at IS NULL", (reason, user), fetch=False)

    def activity(self) -> list[dict]:
        """감사용 사용자별 요약 — 전 기간. 답변 본문은 내보내지 않는다."""
        rows = self._run(
            f"SELECT user_id, (array_agg(role ORDER BY id DESC))[1], count(*), count(DISTINCT conversation_id),"
            " count(*) FILTER (WHERE refused), sum(pii_masked), extract(epoch FROM min(created_at))::float8,"
            " extract(epoch FROM max(created_at))::float8, (array_agg(question ORDER BY id DESC))[1:5]"
            f" FROM {self.s}.turns GROUP BY user_id ORDER BY user_id")
        return [{"user": u, "role": r, "turns": n, "sessions": ns, "refused": nr, "pii_masked": int(pm or 0),
                 "first_active": f, "last_active": la, "recent_questions": list(reversed(qs))}
                for u, r, n, ns, nr, pm, f, la, qs in rows]

    def close(self) -> None:
        self.pool.close()
