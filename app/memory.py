"""대화 기록 — 단기 '대화 맥락'과 영구 '대화 원장'을 나눠 저장한다. (Day015 Redis, Day014·020 PostgreSQL·Alembic, Day029 마스킹)

- 대화 맥락: 멀티턴 질문 보완('그 회사' → 직전 종목)에 쓰는 최근 20턴. 30분 무활동이면 만료(HISTORY_TTL_SEC).
  '대화 지우기'로 비울 수 있다. → Redis(REDIS_URL) — 없으면 원장에서 읽는다.
- 대화 원장: 모든 질문·답변을 지우지 않고 보존하는 감사 기록(준법 감사 화면). → PostgreSQL(DATABASE_URL) — 없으면 메모리.

| REDIS_URL | DATABASE_URL | 대화 맥락            | 대화 원장(감사)            |
|-----------|--------------|----------------------|----------------------------|
| 없음      | 없음         | 메모리               | 메모리 (재시작하면 사라짐) |
| 있음      | 없음         | Redis                | 메모리 (재시작하면 사라짐) |
| 없음      | 있음         | PostgreSQL 열린 세션 | PostgreSQL                 |
| 있음      | 있음         | Redis                | PostgreSQL                 |

URL 이 있어도 연결에 실패하면 메모리로 대체하고 사유를 storage()["notes"] 에 남긴다(/health 로 보임).
운영 중 DB·Redis 오류가 나도 질문·답변은 멈추지 않는다 — 그 턴은 예비 메모리 원장에 두고 오류 수를 센다.
저장하기 전에 질문·답변의 개인정보(주민번호·계좌·전화·이메일)를 가린다.
"""
from __future__ import annotations

import json
import logging
import time
import uuid

from .companies import find_companies, name_of
from .config import settings
from .masking import mask_pii

log = logging.getLogger("stockpick.memory")

REFERENCE_WORDS = ("그 회사", "이 회사", "그 종목", "이 종목", "해당 종목", "해당 회사", "거기", "그곳", "그럼", "그러면")
MAX_TURNS = 20
LEDGER_CAP = 1000  # 메모리 원장의 사용자당 보관 상한(프로세스 메모리 보호)


class MemoryLedger:
    """PostgresLedger 와 같은 메서드를 가진 프로세스 메모리 원장. DB 가 없을 때와 DB 장애 때의 예비용."""
    name = "memory"
    durable = False

    def __init__(self, ttl: int):
        self.ttl = ttl
        self._turns: dict[str, list[dict]] = {}
        self._open: dict[str, int] = {}      # 사용자 → 열린 세션 번호
        self._sessions: dict[str, int] = {}  # 사용자 → 지금까지 연 세션 수

    def _expired(self, user: str) -> bool:
        ts = self._turns.get(user)
        return bool(self.ttl and ts and ts[-1]["conversation"] == self._open.get(user) and time.time() - ts[-1]["ts"] > self.ttl)

    def record(self, user: str, role: str, turn: dict) -> None:
        if user not in self._open or self._expired(user):
            self._sessions[user] = self._sessions.get(user, 0) + 1
            self._open[user] = self._sessions[user]
        self._turns.setdefault(user, []).append({**turn, "role": role, "conversation": self._open[user]})
        self._turns[user] = self._turns[user][-LEDGER_CAP:]

    def recent(self, user: str, limit: int) -> list[dict]:
        if user not in self._open or self._expired(user):
            return []
        return [t for t in self._turns.get(user, []) if t["conversation"] == self._open[user]][-limit:]

    def end_session(self, user: str, reason: str) -> None:
        self._open.pop(user, None)

    def activity(self) -> list[dict]:
        return [{"user": u, "role": ts[-1]["role"], "turns": len(ts), "sessions": len({t["conversation"] for t in ts}),
                 "refused": sum(bool(t.get("refused")) for t in ts), "pii_masked": sum(t.get("pii_masked", 0) for t in ts),
                 "first_active": ts[0]["ts"], "last_active": ts[-1]["ts"],
                 "recent_questions": [t["question"] for t in ts[-5:]]} for u, ts in sorted(self._turns.items()) if ts]

    def close(self) -> None:
        pass


class RedisContext:
    """단기 대화 맥락 — 사용자별 Redis 리스트, 최근 MAX_TURNS 턴, 마지막 대화부터 TTL 뒤 자동 삭제(Day015)."""
    name = "redis"

    def __init__(self, client, ttl: int, prefix: str = "stockpickrag:hist:"):
        self.r, self.ttl, self.prefix = client, ttl, prefix

    def add(self, user: str, turn: dict) -> None:
        key = self.prefix + user
        keep = {k: turn.get(k) for k in ("question", "rewritten", "answer", "refused", "ts")}
        pipe = self.r.pipeline()
        pipe.rpush(key, json.dumps(keep, ensure_ascii=False))
        pipe.ltrim(key, -MAX_TURNS, -1)
        if self.ttl:
            pipe.expire(key, self.ttl)
        pipe.execute()

    def get(self, user: str) -> list[dict]:
        return [json.loads(x) for x in self.r.lrange(self.prefix + user, 0, -1)]

    def clear(self, user: str) -> None:
        self.r.delete(self.prefix + user)


class ConversationStore:
    def __init__(self, redis_url: str | None = None, database_url: str | None = None,
                 ttl: int | None = None, schema: str | None = None, redis_prefix: str = "stockpickrag:hist:"):
        self.ttl = settings.history_ttl_sec if ttl is None else ttl
        self.notes: list[str] = []
        self.errors = 0
        self.spare = MemoryLedger(self.ttl)
        db = settings.database_url if database_url is None else database_url
        self.ledger = self._open_ledger(db, schema or settings.db_schema) if db else self.spare
        url = settings.redis_url if redis_url is None else redis_url
        self.context = self._open_redis(url, redis_prefix) if url else None

    def _open_ledger(self, url: str, schema: str):
        try:
            from .db import PostgresLedger
            led = PostgresLedger(url, schema, self.ttl)
            log.info(json.dumps({"event": "ledger_ready", "backend": "postgres", "schema": schema, "revision": led.revision}))
            return led
        except Exception as e:  # DB 가 죽어 있어도 서비스는 뜬다 — 원장은 메모리로, 사유는 /health 로
            self.notes.append(f"PostgreSQL 연결 실패로 메모리 원장 사용: {type(e).__name__}")
            log.warning("postgres ledger unavailable: %s", e)
            return self.spare

    def _open_redis(self, url: str, prefix: str):
        try:
            import redis
            client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=3, socket_connect_timeout=3)
            client.ping()  # 연결 불가하면 맥락은 원장에서 읽는다 — URL 이 있어도 죽은 Redis 에 멈추지 않는다
            return RedisContext(client, self.ttl, prefix)
        except Exception as e:
            self.notes.append(f"Redis 연결 실패로 원장에서 대화 맥락을 읽음: {type(e).__name__}")
            log.warning("redis unavailable: %s", e)
            return None

    def _fail(self, what: str, e: Exception) -> None:
        self.errors += 1
        log.warning("%s 실패(누적 %d회): %s", what, self.errors, e)

    @property
    def backend(self) -> str:
        """화면 배지용 한 줄 요약: memory / memory+redis / postgres / postgres+redis."""
        return self.ledger.name + (f"+{self.context.name}" if self.context else "")

    def storage(self) -> dict:
        return {"context": self.context.name if self.context else self.ledger.name, "ledger": self.ledger.name,
                "durable": self.ledger.durable, "ttl_sec": self.ttl, "max_turns": MAX_TURNS,
                "revision": getattr(self.ledger, "revision", None), "errors": self.errors, "notes": self.notes}

    def add(self, user: str, turn: dict, role: str = "-") -> None:
        masked = 0
        turn = dict(turn)
        for k in ("question", "rewritten", "answer"):
            if turn.get(k):
                turn[k], counts = mask_pii(turn[k])
                masked += sum(counts.values())
        turn.update(pii_masked=masked, ts=time.time(), turn_key=str(uuid.uuid4()))  # 멱등 키: 재시도해도 원장에 한 번만
        try:
            self.ledger.record(user, role, turn)
        except Exception as e:
            self._fail("원장 기록", e)
            self.spare.record(user, role, turn)
        if self.context:
            try:
                self.context.add(user, turn)
            except Exception as e:
                self._fail("Redis 맥락 기록", e)

    def get(self, user: str) -> list[dict]:
        if self.context:
            try:
                return self.context.get(user)
            except Exception as e:
                self._fail("Redis 맥락 조회", e)
        try:
            return self.ledger.recent(user, MAX_TURNS)
        except Exception as e:
            self._fail("원장 맥락 조회", e)
            return self.spare.recent(user, MAX_TURNS)

    def clear(self, user: str) -> None:
        """대화 맥락만 비운다. 원장의 기록은 감사용으로 남기고 세션만 닫는다(end_reason='cleared')."""
        if self.context:
            try:
                self.context.clear(user)
            except Exception as e:
                self._fail("Redis 맥락 삭제", e)
        for led in {id(self.ledger): self.ledger, id(self.spare): self.spare}.values():
            try:
                led.end_session(user, "cleared")
            except Exception as e:
                self._fail("세션 종료", e)

    def all_activity(self) -> list[dict]:
        """감사용: 전체 사용자의 대화 활동 요약. 준법감시 엔드포인트에서만 쓴다."""
        try:
            return self.ledger.activity()
        except Exception as e:
            self._fail("감사 조회", e)
            return self.spare.activity()

    def close(self) -> None:
        self.ledger.close()


def rewrite_query(question: str, history: list[dict]) -> str:
    """'그 회사 리스크는?' 처럼 앞 대화를 가리키는 질문에 직전 종목명을 채운다."""
    if find_companies(question):
        return question
    ref = next((w for w in REFERENCE_WORDS if w in question), None)
    if not ref:
        return question
    for turn in reversed(history):
        codes = find_companies(turn.get("rewritten") or turn.get("question", ""))
        if codes:  # '그 회사'·'그럼' 같은 가리키는 말 자리에 종목명을 넣는다
            return question.replace(ref, name_of(codes[0]), 1)
    return question
