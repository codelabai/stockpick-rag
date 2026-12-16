"""Day007·008·010·022: API, SSE, Rate limit, 인증 실패 6종 (OAuth 2.1 리소스 서버 기준)"""
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.aserver import KID, PRIVATE_KEY
from app.config import settings

Q = {"question": "누리배터리 투자의견 하향 이유는?"}
ISS = "http://127.0.0.1:8001"
AUD = "https://stockpick-rag.local/api"


def forge(**over):
    """인가 서버의 서명키로 만들었지만 클레임을 조작한 토큰(검증이 잡아내야 한다)."""
    now = int(time.time())
    p = {"sub": "kim.pb", "name": "김모란", "role": "pb", "dept": "강남PB센터", "scope": "research:read",
         "iss": ISS, "aud": AUD, "iat": now, "exp": now + 600, **over}
    return jwt.encode(p, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


def test_auth_failures_six(client):
    assert client.post("/chat", json=Q).status_code == 401                                          # 1 토큰 없음
    assert client.post("/chat", json=Q, headers={"Authorization": "Bearer abc"}).status_code == 401  # 2 형식 오류
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad = jwt.encode({"sub": "kim.pb", "role": "pb", "scope": "research:read", "aud": AUD, "iss": ISS,
                      "exp": time.time() + 60}, other_key, algorithm="RS256", headers={"kid": KID})
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {bad}"}).status_code == 401  # 3 서명 위조
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {forge(exp=int(time.time()) - 10)}"}).status_code == 401  # 4 만료
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {forge(aud='https://other-api.corp')}"}).status_code == 401  # 5 aud 불일치(토큰 무단 전달 차단)
    assert client.post("/chat", json=Q, headers={"Authorization": f"Bearer {forge(iss='https://evil.example')}"}).status_code == 401  # 6 issuer 불일치


def test_validation_error(client, login):
    assert client.post("/chat", json={"question": ""}, headers=login()).status_code == 422


def test_documents_by_role(client, login):
    assert client.get("/documents", headers=login("kim.pb")).json()["visible"] == 9
    assert client.get("/documents", headers=login("lee.analyst")).json()["visible"] == 9
    assert client.get("/documents", headers=login("park.comp")).json()["visible"] == 10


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


def test_stepup_audit_endpoint(client, login):
    """Day016: 권한 없는 토큰은 403 insufficient_scope + scope 힌트, 준법감시는 통과."""
    r = client.get("/audit/conversations", headers=login("kim.pb"))  # pb 는 audit:read 가 없다
    assert r.status_code == 403
    www = r.headers["www-authenticate"]
    assert 'error="insufficient_scope"' in www and "audit:read" in www  # 필요 scope 힌트
    client.post("/chat", json=Q, headers=login("park.comp"))  # 감사 대상 활동을 하나 만든다
    r = client.get("/audit/conversations", headers=login("park.comp"))
    assert r.status_code == 200
    assert any(a["user"] == "park.comp" for a in r.json()["activity"])
    assert isinstance(r.json()["auth"], list)   # 인가 서버가 남긴 로그인·권한 상승 기록도 함께 본다


def test_prm_discovery_chain(client):
    """Day011: 401 → WWW-Authenticate 의 resource_metadata → PRM 문서 → 인가 서버 발견."""
    r = client.post("/chat", json=Q)
    assert r.status_code == 401
    www = r.headers["www-authenticate"]
    assert "resource_metadata=" in www
    prm = client.get("/.well-known/oauth-protected-resource").json()
    assert prm["resource"] == "https://stockpick-rag.local/api"
    assert prm["authorization_servers"] == ["http://127.0.0.1:8001"]
    assert "audit:read" in prm["scopes_supported"]
