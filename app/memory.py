"""대화 기록과 멀티턴 질문 재작성. (Day015 Redis 대화 상태)

REDIS_URL 이 있으면 Redis 리스트에, 없으면 메모리에 저장한다. 인터페이스는 같다.
"""
from __future__ import annotations

import json
import time

from .companies import find_companies, name_of
from .config import settings

REFERENCE_WORDS = ("그 회사", "이 회사", "그 종목", "이 종목", "해당 종목", "해당 회사", "거기", "그곳", "그럼", "그러면")
MAX_TURNS = 20


class ConversationStore:
    def __init__(self, redis_url: str | None = None):
        self._mem: dict[str, list[dict]] = {}
        self._redis = None
        url = settings.redis_url if redis_url is None else redis_url
        if url:
            try:
                import redis
                client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2,
                                              socket_connect_timeout=2)
                client.ping()  # 연결 불가하면 메모리로 폴백 — URL 이 있어도 죽은 Redis 에 멈추지 않는다
                self._redis = client
            except Exception:
                self._redis = None

    @property
    def backend(self) -> str:
        return "redis" if self._redis else "memory"

    def add(self, user: str, turn: dict) -> None:
        turn = {**turn, "ts": time.time()}
        if self._redis:
            key = f"stockpick:hist:{user}"
            self._redis.rpush(key, json.dumps(turn, ensure_ascii=False))
            self._redis.ltrim(key, -MAX_TURNS, -1)
        else:
            self._mem.setdefault(user, []).append(turn)
            self._mem[user] = self._mem[user][-MAX_TURNS:]

    def get(self, user: str) -> list[dict]:
        if self._redis:
            return [json.loads(x) for x in self._redis.lrange(f"stockpick:hist:{user}", 0, -1)]
        return list(self._mem.get(user, []))

    def clear(self, user: str) -> None:
        if self._redis:
            self._redis.delete(f"stockpick:hist:{user}")
        else:
            self._mem.pop(user, None)

    def all_activity(self) -> list[dict]:
        """감사용: 전체 사용자의 대화 활동 요약. 준법감시 엔드포인트에서만 쓴다."""
        if self._redis:
            out = []
            for key in self._redis.scan_iter("stockpick:hist:*"):
                user = key.rsplit(":", 1)[-1]
                turns = [json.loads(x) for x in self._redis.lrange(key, 0, -1)]
                out.append({"user": user, "turns": len(turns),
                            "recent_questions": [t["question"] for t in turns[-5:]],
                            "last_active": max(t["ts"] for t in turns)})
            return sorted(out, key=lambda x: x["user"])
        return [{"user": u, "turns": len(ts),
                 "recent_questions": [t["question"] for t in ts[-5:]],
                 "last_active": max(t["ts"] for t in ts)} for u, ts in sorted(self._mem.items()) if ts]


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

