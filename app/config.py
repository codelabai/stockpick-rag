"""환경 설정. (Day006 프로젝트 구조, Day007 설정 주입)"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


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
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", ""))
    rate_limit_per_min: int = 30
    chunk_max_chars: int = 220
    top_k: int = 4
    min_evidence: float = 0.30
    as_url: str = field(default_factory=lambda: os.getenv("AS_URL", "http://127.0.0.1:8001"))  # 인가 서버
    resource_uri: str = field(default_factory=lambda: os.getenv("RESOURCE_URI", "https://stockpick-rag.local/api"))


settings = Settings()
