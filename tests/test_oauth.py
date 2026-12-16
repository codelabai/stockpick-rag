"""Day009·012·013·016: OAuth 2.1 + PKCE 인가 서버 플로우 테스트"""
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi.testclient import TestClient

from app import aserver, authlog
from app.aserver import app as as_app
from app.auth import TokenError, verify
from app.pkce import make_challenge, make_verifier

as_client = TestClient(as_app)
REDIRECT = "http://localhost:8501/callback"
RESOURCE = "https://stockpick-rag.local/api"


def authorize(username="kim.pb", password="demo1234", scope="research:read", verifier=None, **over):
    v = verifier or make_verifier()
    data = {"response_type": "code", "client_id": "stockpick-ui", "redirect_uri": REDIRECT,
            "code_challenge": make_challenge(v), "code_challenge_method": "S256", "state": "s1",
            "scope": scope, "resource": RESOURCE, "username": username, "password": password, **over}
    r = as_client.post("/authorize", data=data, follow_redirects=False)
    return v, r


def exchange(code, verifier, **over):
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": "stockpick-ui", "code_verifier": verifier, "resource": RESOURCE, **over}
    return as_client.post("/token", data=data)


def full_flow(username="kim.pb", scope="research:read"):
    v, r = authorize(username=username, scope=scope)
    assert r.status_code == 302, r.json()
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    r = exchange(code, v)
    assert r.status_code == 200, r.json()
    return r.json()["access_token"]


def test_full_pkce_flow_and_verify(jwks_keys):
    token = full_flow()
    user = verify(token, {"research:read"})
    assert user.username == "kim.pb" and "research:read" in user.scope


def test_metadata_and_jwks_endpoints():
    meta = as_client.get("/.well-known/oauth-authorization-server").json()
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["grant_types_supported"] == ["authorization_code"]  # OAuth 2.1: implicit·password 없음
    keys = as_client.get("/jwks.json").json()["keys"]
    assert keys[0]["use"] == "sig" and keys[0]["alg"] == "RS256"


def test_wrong_verifier_rejected():
    v, r = authorize()
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    r = exchange(code, make_verifier())  # 다른 verifier — 코드를 가로챈 공격자 상황
    assert r.status_code == 400 and r.json()["detail"]["error"] == "invalid_grant"


def test_code_single_use():
    v, r = authorize()
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    assert exchange(code, v).status_code == 200
    r = exchange(code, v)  # 같은 코드 재사용
    assert r.status_code == 400 and r.json()["detail"]["error"] == "invalid_grant"


def test_redirect_uri_must_match_exactly():
    v, r = authorize(redirect_uri="http://localhost:8501/evil")
    assert r.status_code == 400 and "redirect_uri" in str(r.json()["detail"])
    # 등록값과 다르면 리다이렉트 자체를 하지 않는다 — 코드가 새지 않는다
    assert "location" not in r.headers


def test_wrong_password_access_denied():
    v, r = authorize(password="wrong")
    assert r.status_code == 401 and r.json()["detail"]["error"] == "access_denied"


def test_role_scope_ceiling():
    """pb 가 audit:read 를 요청해도 역할 밖 scope 는 발급되지 않는다."""
    v, r = authorize(scope="research:read audit:read")
    assert r.status_code == 400 and r.json()["detail"]["error"] == "invalid_scope"
    # 준법감시는 가능
    v, r = authorize(username="park.comp", scope="research:read audit:read")
    assert r.status_code == 302


def test_unknown_resource_invalid_target():
    v, r = authorize(resource="https://evil-api.corp")
    assert r.status_code == 400 and r.json()["detail"]["error"] == "invalid_target"


def test_aud_binding_in_issued_token(jwks_keys):
    """Day012·013: 발급된 토큰의 aud 는 리소스로 묶여 있고, 다른 용도의 검증에는 실패한다."""
    token = full_flow()
    user = verify(token, {"research:read"})
    assert user.username == "kim.pb"
    # insufficient_scope: audit:read 필요 작업에 research 토큰 사용
    with pytest.raises(TokenError) as e:
        verify(token, {"audit:read"})
    assert e.value.error == "insufficient_scope" and e.value.status == 403
    assert "audit:read" in e.value.scope  # step-up 힌트


# ---------------------------------------------------------------- 로그인 보호 (Day010 제한 · Day016 step-up)
@pytest.fixture()
def fresh_fails():
    aserver.FAILS.clear()
    yield
    aserver.FAILS.clear()


def test_lockout_after_repeated_failures(fresh_fails):
    n = aserver.settings.login_max_fails
    for _ in range(n - 1):
        _, r = authorize(username='lee.analyst', password='wrong')
        assert r.status_code == 401
    _, r = authorize(username='lee.analyst', password='wrong')
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0       # n 번째 실패에서 잠긴다
    _, r = authorize(username='lee.analyst')                                                     # 잠긴 동안은 맞는 비밀번호도 거부
    assert r.status_code == 429
    aserver.FAILS['lee.analyst']["until"] = 0                                 # 잠금 시간이 지나면
    _, r = authorize(username='lee.analyst')
    assert r.status_code == 302


def test_success_resets_failure_count(fresh_fails):
    for _ in range(aserver.settings.login_max_fails - 1):
        authorize(username='kim.pb', password='wrong')
    _, r = authorize(username='kim.pb')
    assert r.status_code == 302 and 'kim.pb' not in aserver.FAILS
    _, r = authorize(username='kim.pb', password='wrong')
    assert r.status_code == 401                                              # 다시 1회부터 센다


def test_password_hash_salted_per_account():
    (s1, h1), (s2, h2) = aserver.CREDENTIALS['lee.analyst'], aserver.CREDENTIALS['kim.pb']
    assert s1 != s2 and h1 != h2                                             # 같은 비밀번호라도 해시가 다르다
    assert aserver.authenticate('lee.analyst', aserver.settings.demo_password)["name"]
    assert aserver.authenticate("nobody", aserver.settings.demo_password) is None
    assert all("pw" not in u for u in aserver.USERS.values())                # 계정 원장에 해시를 두지 않는다


def test_empty_scope_gets_role_default_login_scope(fresh_fails):
    """scope 를 비우면 역할별 기본 로그인 scope — 권한 상승 scope 는 들어가지 않는다."""
    v, r = authorize(username='park.comp', scope='')
    t = exchange(parse_qs(urlparse(r.headers["location"]).query)["code"][0], v)
    assert t.status_code == 200 and set(t.json()["scope"].split()) == set(['draft:read', 'research:read']) and t.json()["expires_in"] == aserver.TOKEN_TTL


def test_step_up_token_is_short_lived_and_audited(fresh_fails):
    v, r = authorize(username='park.comp', scope='research:read draft:read audit:read')
    t = exchange(parse_qs(urlparse(r.headers["location"]).query)["code"][0], v)
    assert t.status_code == 200 and t.json()["expires_in"] == aserver.STEPUP_TTL
    c = jwt.decode(t.json()["access_token"], options={"verify_signature": False})
    assert c["exp"] - c["iat"] == aserver.STEPUP_TTL and 'audit:read' in c["scope"].split()
    authorize(username='kim.pb', password='wrong')
    events = [(a["event"], a["user"]) for a in authlog.recent(20)]
    assert ("step_up", 'park.comp') in events and ("login_failed", 'kim.pb') in events
    assert all("password" not in a and "pw" not in a for a in authlog.recent(20))
