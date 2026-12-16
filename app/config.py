"""환경 설정. (Day006 프로젝트 구조, Day007 설정 주입)"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _redis_url() -> str:
    """Upstash 는 TLS 전용이라 redis:// 로 적으면 서버가 연결을 끊고, 저장소가 조용히 메모리로 떨어진다(2026-12-15 발견).
    Upstash 주소면 rediss:// 로 바로잡는다."""
    url = os.getenv("REDIS_URL", "").strip()
    if url.startswith("redis://") and (urlparse(url).hostname or "").endswith(".upstash.io"):
        url = "rediss://" + url[len("redis://"):]
    return url


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()  # "KEY=" 처럼 빈 값이면 기본값
    return int(raw) if raw else default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = ROOT / "data"
    jwt_minutes: int = 120
    gemini_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    openai_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    # 기본 모델이 한도 초과(429)·과부하(503)일 때 차례로 쓸 대체 모델(쉼표 구분). 무료 등급 한도는 모델별로 따로 센다
    gemini_fallback_models: tuple = field(default_factory=lambda: tuple(
        m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite,gemini-flash-lite-latest").split(",") if m.strip()))
    # 대화 기록 (Day015 Redis · Day014/020 PostgreSQL·Alembic) — 비어 있으면 프로세스 메모리
    redis_url: str = field(default_factory=_redis_url)                                    # 단기 대화 맥락(멀티턴)
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip())  # 영구 대화 원장(감사) + 지식 색인(pgvector)
    db_schema: str = field(default_factory=lambda: os.getenv("DB_SCHEMA", "").strip() or "stockpick_rag")
    # GraphRAG 그래프의 Neo4j(AuraDB) 거울 — 비어 있으면 인메모리만. 검색은 언제나 인메모리 그래프로 한다
    neo4j_uri: str = field(default_factory=lambda: os.getenv("NEO4J_URI", "").strip())
    neo4j_username: str = field(default_factory=lambda: (os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER") or "neo4j").strip())
    neo4j_password: str = field(default_factory=lambda: os.getenv("NEO4J_PASSWORD", "").strip())
    # 공유 AuraDB 에서 이 프로젝트 그래프를 가리는 scope (무료 인스턴스는 DB 가 하나라 프로젝트별로 나눠 쓴다)
    neo4j_scope: str = field(default_factory=lambda: os.getenv("NEO4J_SCOPE", "stockpickrag").strip())
    history_ttl_sec: int = field(default_factory=lambda: _int_env("HISTORY_TTL_SEC", 1800))  # 무활동 시 대화 맥락 만료(0=만료 없음)
    rate_limit_per_min: int = 30
    chunk_max_chars: int = 220
    top_k: int = 4
    min_evidence: float = 0.30
    as_url: str = field(default_factory=lambda: os.getenv("AS_URL", "http://127.0.0.1:8001"))  # 인가 서버
    # 로그인 보호(Day010 제한 · Day016 step-up) — 연속 실패가 이만큼이면 그 아이디를 잠근다. 시연 비밀번호는 환경 변수로 바꾼다.
    login_max_fails: int = field(default_factory=lambda: _int_env("LOGIN_MAX_FAILS", 5))
    login_lock_sec: int = field(default_factory=lambda: _int_env("LOGIN_LOCK_SEC", 300))
    demo_password: str = field(default_factory=lambda: os.getenv("DEMO_PASSWORD", "demo1234"))
    state_dir: Path = field(default_factory=lambda: Path(os.getenv("STATE_DIR") or ROOT / "data" / "state"))  # 로그인 감사 기록(git 무시)
    resource_uri: str = field(default_factory=lambda: os.getenv("RESOURCE_URI", "https://stockpick-rag.local/api"))


settings = Settings()
