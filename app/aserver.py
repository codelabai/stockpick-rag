"""OAuth 2.1 인가 서버. (Day009 OAuth 2.1 + PKCE, Day012 Resource Indicator)

리소스 서버(app.main)와 분리된 독립 서버다. 토큰은 RS256(비대칭키)으로 서명하므로
리소스 서버는 공개키(JWKS)만으로 검증할 수 있고 서명 비밀키를 공유하지 않는다.

실행: uvicorn app.aserver:app --port 8001

OAuth 2.1 핵심 규칙(커리큘럼 mini_as 와 동일):
- 인가 코드 흐름만 사용(implicit, password grant 제거)
- 모든 클라이언트에 PKCE 필수, S256 사용
- redirect_uri 정확히 일치, 인가 코드는 1회용·짧은 수명

단순화(데모): 사용자 인증은 브라우저 로그인 페이지 대신 authorize 요청의 계정 정보로 대신한다.
실제 운영에서는 브라우저가 인가 서버의 로그인 페이지로 리다이렉트되고 클라이언트는 비밀번호를 볼 수 없다.
Streamlit Cloud 처럼 외부에 포트가 하나만 열리는 환경에서는 브라우저가 인가 서버에 닿을 수 없어
클라이언트 백엔드가 사용자 에이전트 역할을 겸한다.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import RedirectResponse

from . import pkce
from .config import settings

ISSUER = settings.as_url
RESOURCE = settings.resource_uri  # 리소스 지표(RFC 8707): 토큰이 어느 서버에서 쓸 것인가를 못 박는다

# 시연용 클라이언트 등록부. redirect_uri 는 정확히 일치해야 한다.
CLIENTS = {
    "stockpick-ui": {
        "redirect_uris": {"http://localhost:8501/callback"},
        "scopes": {"research:read", "draft:read", "audit:read"},
    }
}

# 역할별 허용 scope. 사용자가 아무리 넓은 scope 를 요청해도 역할 밖은 발급되지 않는다.
ROLE_SCOPES = {
    "pb": {"research:read"},
    "analyst": {"research:read", "draft:read"},
    "compliance": {"research:read", "draft:read", "audit:read"},
}

CODE_TTL = 60
TOKEN_TTL = 7200

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
KID = "key-1"

app = FastAPI(title="stockpick-rag Authorization Server")
CODES: dict[str, dict] = {}  # code → 발급 정보. 운영에서는 Redis/DB 에 둔다(1회용·만료 관리)

_SALT = b"stockpick-demo-salt"


def hash_pw(pw: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), _SALT, 100_000).hex()


# 시연용 계정(비밀번호는 모두 demo1234). 계정 원장은 인가 서버만 가진다 — 리소스 서버는 토큰만 믿는다.
USERS = {
    "kim.pb": {"name": "김모란", "role": "pb", "dept": "강남PB센터", "pw": hash_pw("demo1234")},
    "lee.analyst": {"name": "이오리", "role": "analyst", "dept": "리서치센터", "pw": hash_pw("demo1234")},
    "park.comp": {"name": "박미금", "role": "compliance", "dept": "준법감시팀", "pw": hash_pw("demo1234")},
}


def authenticate(username: str, password: str) -> dict | None:
    rec = USERS.get(username)
    if rec and hmac.compare_digest(rec["pw"], hash_pw(password)):
        return {"username": username, **{k: v for k, v in rec.items() if k != "pw"}}
    return None


def oauth_error(error: str, desc: str, status: int = 400):
    raise HTTPException(status, {"error": error, "error_description": desc})


@app.get("/.well-known/oauth-authorization-server")
def metadata() -> dict:
    """RFC 8414 인가 서버 메타데이터: 클라이언트가 엔드포인트를 자동으로 찾는다."""
    return {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
            "jwks_uri": f"{ISSUER}/jwks.json", "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"], "code_challenge_methods_supported": ["S256"]}


@app.post("/authorize")
def authorize(response_type: str = Form(), client_id: str = Form(), redirect_uri: str = Form(),
              code_challenge: str = Form(), state: str = Form(), username: str = Form(), password: str = Form(),
              code_challenge_method: str = Form("S256"), scope: str = Form("research:read"),
              resource: str = Form("")):
    """인가 코드 발급. 성공하면 302 로 redirect_uri 에 코드를 싣고 돌려보낸다(스펙 그대로).

    클라이언트는 리다이렉트를 따라가지 않고 Location 헤더에서 코드를 읽는다(백엔드가 사용자 에이전트를 겸함).
    """
    client = CLIENTS.get(client_id)
    if not client:
        oauth_error("invalid_client", "등록되지 않은 클라이언트")
    if redirect_uri not in client["redirect_uris"]:
        # redirect_uri 가 일치하지 않으면 절대 리다이렉트하지 않는다 — 코드가 공격자에게 새는 것을 막는 핵심
        oauth_error("invalid_request", "redirect_uri 불일치")
    if response_type != "code":
        oauth_error("unsupported_response_type", "OAuth 2.1 은 code 만 지원")
    if code_challenge_method != "S256":
        oauth_error("invalid_request", "PKCE 는 S256 만 허용")
    if resource and resource != RESOURCE:
        oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")  # RFC 8707 invalid_target
    user = authenticate(username, password)
    if not user:
        oauth_error("access_denied", "아이디 또는 비밀번호가 올바르지 않습니다", 401)
    allowed = ROLE_SCOPES[user["role"]] & client["scopes"]
    requested = set(scope.split())
    if not requested <= allowed:
        oauth_error("invalid_scope", f"허용되지 않은 scope 요청: {' '.join(sorted(requested - allowed))}")
    code = secrets.token_urlsafe(24)
    CODES[code] = {"client_id": client_id, "redirect_uri": redirect_uri, "challenge": code_challenge,
                   "scope": " ".join(sorted(requested)), "user": user, "exp": time.time() + CODE_TTL}
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=302)


def issue_token(user: dict, client_id: str, scope: str, resource: str = RESOURCE) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": user["username"], "name": user["name"], "role": user["role"],
              "dept": user["dept"], "client_id": client_id, "scope": scope, "aud": resource,
              "iat": now, "exp": now + TOKEN_TTL, "jti": secrets.token_hex(8)}
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


@app.post("/token")
def token(grant_type: str = Form(), code: str = Form(), redirect_uri: str = Form(), client_id: str = Form(),
          code_verifier: str = Form(), resource: str = Form("")) -> dict:
    if grant_type != "authorization_code":
        oauth_error("unsupported_grant_type", "authorization_code 만 지원")
    if resource and resource != RESOURCE:
        oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")
    info = CODES.pop(code, None)  # 꺼내는 순간 삭제 — 인가 코드는 1회용이다
    if not info or info["exp"] < time.time():
        oauth_error("invalid_grant", "없거나 만료되었거나 이미 사용된 코드")
    if info["client_id"] != client_id or info["redirect_uri"] != redirect_uri:
        oauth_error("invalid_grant", "client_id 또는 redirect_uri 불일치")
    if not pkce.verify(code_verifier, info["challenge"]):
        oauth_error("invalid_grant", "PKCE 검증 실패 — 코드를 가로챘어도 verifier 없이는 토큰을 받을 수 없다")
    access = issue_token(info["user"], client_id, info["scope"])
    return {"access_token": access, "token_type": "Bearer", "expires_in": TOKEN_TTL, "scope": info["scope"]}


@app.get("/jwks.json")
def jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(PUBLIC_KEY, as_dict=True) | {"kid": KID, "use": "sig", "alg": "RS256"}
    return {"keys": [jwk]}


def _build_sig() -> str:
    try:
        from .buildsig import code_hash
        return code_hash()
    except Exception:
        return ""


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "issuer": ISSUER, "build": _build_sig()}
