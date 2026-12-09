"""Day007·008·010·022: API, SSE, Rate limit, 인증 실패 6종"""
import time

import jwt

from app.auth import AUDIENCE, ISSUER
from app.config import settings

Q = {"question": "누리배터리 투자의견 하향 이유는?"}


def _token(**over):
    now = int(time.time())
    p = {"sub": "kim.pb", "role": "pb", "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + 600, **over}
    return jwt.encode(p, over.pop("_key", settings.jwt_secret), algorithm="HS256")


def test_auth_failures_six(client):
    assert client.post("/chat", json=Q).status_code == 401                                      # 1 토큰 없음
    assert client.post("/chat", json=Q, headers={"Authorization": "Bearer abc"}).status_code == 401  # 2 형식 오류
    bad = jwt.encode({"sub": "kim.pb", "role": "pb", "aud": AUDIENCE, "iss": ISSUER, "exp": time.time() + 60}, "x" * 32, algorithm="HS256")
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {bad}"}).status_code == 401  # 3 서명 위조
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {_token(exp=int(time.time()) - 10)}"}).status_code == 401  # 4 만료
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {_token(aud='other-api')}"}).status_code == 401  # 5 audience 불일치
    r = client.post("/chat", json=Q, headers={"Authorization": f"Bearer {_token(role='compliance')}"})
    assert r.status_code == 401                                                                  # 6 역할 위조
    assert client.post("/auth/login", json={"username": "kim.pb", "password": "wrong"}).status_code == 401


def test_validation_error(client, login):
    assert client.post("/chat", json={"question": ""}, headers=login()).status_code == 422


def test_documents_by_role(client, login):
    assert client.get("/documents", headers=login("kim.pb")).json()["visible"] == 7
    assert client.get("/documents", headers=login("lee.analyst")).json()["visible"] == 7
    assert client.get("/documents", headers=login("park.comp")).json()["visible"] == 8


def test_sse_stream_order(client, login):
    r = client.post("/chat/stream", json=Q, headers=login())
    events = [l.split(": ", 1)[1] for l in r.text.splitlines() if l.startswith("event:")]
    assert events[0] == "meta" and events[-1] == "done" and events.count("token") > 5


def test_rate_limit(client, login):
    h = login("lee.analyst")
    codes = [client.post("/search", json=Q, headers=h).status_code for _ in range(settings.rate_limit_per_min + 1)]
    assert codes[-1] == 429 and codes[0] == 200


def test_history_roundtrip(client, login):
    h = login("park.comp")
    client.delete("/history", headers=h)
    client.post("/chat", json=Q, headers=h)
    assert len(client.get("/history", headers=h).json()["turns"]) == 1
