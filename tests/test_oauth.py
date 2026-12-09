"""Day009·012·013·016: OAuth 2.1 + PKCE 인가 서버 플로우 테스트"""
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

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
