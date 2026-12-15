"""대화 기록 저장소 — 대화 맥락(Redis·메모리)과 대화 원장(PostgreSQL·메모리). (Day015, Day014·020, Day029)

메모리 경로는 항상 돈다. 실제 PostgreSQL·Redis 는 주소를 줄 때만 돈다(없으면 skip):
  TEST_DATABASE_URL=postgresql://...  → 매번 새 스키마(sr_test_xxxx)를 만들고 끝나면 통째로 지운다
  TEST_REDIS_URL=rediss://...         → 매번 새 키 접두어를 쓰고 끝나면 지운다
운영 주소(DATABASE_URL·REDIS_URL)를 그대로 넣어도 운영 데이터와 섞이지 않는다.
"""
import os
import time
import uuid

import pytest

from app.memory import MAX_TURNS, ConversationStore

TURN = {"question": "한빛반도체 실적 개선 요인은?", "rewritten": None, "answer": "- HBM 비중 확대 [1]", "refused": False,
        "refusal_type": None, "model": "mock-extractive", "cited": ["RPT-HANBIT#0"], "issues": 0}


def _turn(q: str, **kw) -> dict:
    return {**TURN, "question": q, **kw}


# ---------------------------------------------------------------- 공통 동작 (모든 백엔드)
def _contract(store: ConversationStore) -> None:
    """어느 조합이든 지켜야 하는 약속: 맥락은 비울 수 있고, 원장(감사)은 지워지지 않는다."""
    store.add("kim.pb", _turn("한빛반도체 실적 개선 요인은?"), role="pb")
    store.add("kim.pb", _turn("그 회사 리스크는?", rewritten="한빛반도체 리스크는?"), role="pb")
    store.add("lee.analyst", _turn("고객 A 연락처 010-2345-6789 알려줘", refused=True, refusal_type="no_evidence"), role="analyst")

    got = store.get("kim.pb")
    assert [t["question"] for t in got] == ["한빛반도체 실적 개선 요인은?", "그 회사 리스크는?"]
    assert got[1]["rewritten"] == "한빛반도체 리스크는?" and all("ts" in t for t in got)

    store.clear("kim.pb")
    assert store.get("kim.pb") == []                 # 대화 맥락은 비워진다
    store.add("kim.pb", _turn("누리배터리 리스크는?"), role="pb")
    assert [t["question"] for t in store.get("kim.pb")] == ["누리배터리 리스크는?"]

    act = {a["user"]: a for a in store.all_activity()}
    kim, lee = act["kim.pb"], act["lee.analyst"]
    assert kim["turns"] == 3 and kim["sessions"] == 2  # 지운 대화도 감사 원장에는 남고, 세션은 둘로 나뉜다
    assert kim["role"] == "pb" and kim["recent_questions"][-1] == "누리배터리 리스크는?"
    assert lee["refused"] == 1 and lee["pii_masked"] == 1
    assert "010-2345-6789" not in " ".join(lee["recent_questions"])  # 저장 전에 개인정보를 가린다(Day029)
    assert kim["first_active"] <= kim["last_active"]


def test_memory_store_contract():
    store = ConversationStore(redis_url="", database_url="")
    assert store.backend == "memory" and store.storage()["durable"] is False
    _contract(store)


def test_memory_context_keeps_last_turns_only():
    store = ConversationStore(redis_url="", database_url="")
    for i in range(MAX_TURNS + 5):
        store.add("u", _turn(f"질문 {i}"))
    got = store.get("u")
    assert len(got) == MAX_TURNS and got[-1]["question"] == f"질문 {MAX_TURNS + 4}"
    assert store.all_activity()[0]["turns"] == MAX_TURNS + 5  # 원장은 자르지 않는다


def test_memory_context_expires_after_idle_ttl(monkeypatch):
    store = ConversationStore(redis_url="", database_url="", ttl=1800)
    store.add("u", _turn("한빛반도체 실적은?"))
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 1801)    # 30분 넘게 말이 없으면 '그 회사'가 가리킬 맥락이 없다
    assert store.get("u") == []
    store.add("u", _turn("누리배터리 실적은?"))
    assert [t["question"] for t in store.get("u")] == ["누리배터리 실적은?"]
    assert store.all_activity()[0]["sessions"] == 2


def test_unreachable_backends_fall_back_to_memory():
    """주소가 있어도 연결이 안 되면 서비스는 메모리로 뜨고, 사유를 남긴다(/health storage.notes)."""
    store = ConversationStore(redis_url="redis://redis.invalid:6379/0", database_url="postgresql://u:p@db.invalid:5432/x")
    s = store.storage()
    assert store.backend == "memory" and s["ledger"] == "memory" and len(s["notes"]) == 2
    _contract(store)


def test_upstash_url_is_upgraded_to_tls(monkeypatch):
    from app.config import _redis_url
    monkeypatch.setenv("REDIS_URL", "redis://default:pw@apn1-xx.upstash.io:6379")
    assert _redis_url() == "rediss://default:pw@apn1-xx.upstash.io:6379"
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    assert _redis_url() == "redis://localhost:6379/0"  # 로컬 Redis 는 그대로


def test_health_reports_storage(client):
    s = client.get("/health").json()["storage"]
    assert s["ledger"] == "memory" and s["context"] == "memory" and s["ttl_sec"] == 1800


def test_chat_turn_reaches_audit_ledger(client, login):
    client.post("/chat", json={"question": "한빛반도체 실적 개선 요인은?"}, headers=login("kim.pb"))
    r = client.get("/audit/conversations", headers=login("park.comp")).json()
    kim = {a["user"]: a for a in r["activity"]}["kim.pb"]
    assert kim["role"] == "pb" and kim["turns"] >= 1 and r["storage"]["ledger"] == "memory"


# ---------------------------------------------------------------- 실제 PostgreSQL (opt-in)
PG_URL = os.getenv("TEST_DATABASE_URL", "")
REDIS_URL = os.getenv("TEST_REDIS_URL", "")


@pytest.fixture()
def pg_schema():
    if not PG_URL:
        pytest.skip("TEST_DATABASE_URL 없음")
    import psycopg
    schema = f"sr_test_{uuid.uuid4().hex[:8]}"
    yield schema
    with psycopg.connect(PG_URL, autocommit=True, prepare_threshold=None) as c:
        c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_postgres_store_contract(pg_schema):
    store = ConversationStore(redis_url="", database_url=PG_URL, schema=pg_schema)
    try:
        s = store.storage()
        assert store.backend == "postgres" and s["durable"] and s["revision"] == "0002" and not s["notes"]
        _contract(store)
        assert store.errors == 0
    finally:
        store.close()


def test_postgres_survives_restart_and_migration_is_idempotent(pg_schema):
    """API 를 다시 띄워도(새 저장소 객체) 대화 맥락과 감사 원장이 그대로다 — 메모리와의 핵심 차이."""
    first = ConversationStore(redis_url="", database_url=PG_URL, schema=pg_schema)
    first.add("kim.pb", _turn("한빛반도체 실적 개선 요인은?"), role="pb")
    first.close()
    second = ConversationStore(redis_url="", database_url=PG_URL, schema=pg_schema)  # 마이그레이션을 다시 돌려도 안전
    try:
        assert [t["question"] for t in second.get("kim.pb")] == ["한빛반도체 실적 개선 요인은?"]
        assert second.all_activity()[0]["turns"] == 1
    finally:
        second.close()


def test_postgres_record_is_idempotent(pg_schema):
    """연결이 끊겨 같은 턴을 다시 보내도(_run 재시도) turn_key 가 같으면 원장에 한 번만 들어간다."""
    store = ConversationStore(redis_url="", database_url=PG_URL, schema=pg_schema)
    try:
        turn = {**_turn("한빛반도체 실적은?"), "turn_key": str(uuid.uuid4()), "ts": time.time()}
        store.ledger.record("u", "pb", turn)
        store.ledger.record("u", "pb", turn)
        assert store.all_activity()[0]["turns"] == 1
    finally:
        store.close()


def test_postgres_session_times_out(pg_schema):
    import psycopg
    store = ConversationStore(redis_url="", database_url=PG_URL, schema=pg_schema, ttl=2)
    try:
        store.add("u", _turn("한빛반도체 실적은?"), role="pb")
        time.sleep(2.6)
        assert store.get("u") == []
        store.add("u", _turn("누리배터리 실적은?"), role="pb")
        assert [t["question"] for t in store.get("u")] == ["누리배터리 실적은?"]
    finally:
        store.close()
    with psycopg.connect(PG_URL, autocommit=True, prepare_threshold=None) as c:
        reasons = [r for (r,) in c.execute(f'SELECT end_reason FROM "{pg_schema}".conversations ORDER BY id')]
    assert reasons == ["timeout", None]


# ---------------------------------------------------------------- 실제 Redis (opt-in)
@pytest.fixture()
def redis_prefix():
    if not REDIS_URL:
        pytest.skip("TEST_REDIS_URL 없음")
    import redis
    prefix = f"stockpick-test:{uuid.uuid4().hex[:8]}:"
    yield prefix
    r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    for k in r.scan_iter(prefix + "*"):
        r.delete(k)


def test_redis_context_contract(redis_prefix):
    store = ConversationStore(redis_url=REDIS_URL, database_url="", redis_prefix=redis_prefix)
    assert store.backend == "memory+redis" and store.storage()["context"] == "redis"
    _contract(store)
    store.add("u", _turn("한빛반도체 실적은?"))
    ttl = store.context.r.ttl(redis_prefix + "u")
    assert 0 < ttl <= 1800  # 마지막 대화부터 30분 뒤 Redis 가 스스로 지운다(Day015 TTL)


def test_postgres_and_redis_together(pg_schema, redis_prefix):
    store = ConversationStore(redis_url=REDIS_URL, database_url=PG_URL, schema=pg_schema, redis_prefix=redis_prefix)
    try:
        assert store.backend == "postgres+redis"
        _contract(store)
        store.context.clear("kim.pb")  # Redis 맥락이 사라져도(만료·장애) 원장은 그대로
        assert {a["user"]: a for a in store.all_activity()}["kim.pb"]["turns"] == 3
    finally:
        store.close()
