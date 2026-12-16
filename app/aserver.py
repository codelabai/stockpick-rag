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

로그인 보호(Day010 제한 · Day016 step-up): 비밀번호는 계정마다 다른 솔트로 해시하고(PBKDF2), 연속 실패가 쌓이면 아이디를
잠근다(429 + Retry-After). 권한 상승 scope 가 든 토큰은 비밀번호를 다시 입력해야 받고 10분만 유효하다.
로그인 성공·실패·잠금·권한 상승은 감사 기록(authlog)에 남긴다.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import RedirectResponse

from . import authlog, pkce
from .buildsig import code_hash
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
STEPUP_TTL = 600
STEP_UP = {"audit:read"}  # 로그인 때는 받지 않고 필요할 때 다시 요청(Day016) — 비밀번호 재입력 + 10분짜리 토큰

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
KID = "key-1"

app = FastAPI(title="stockpick-rag Authorization Server")
CODES: dict[str, dict] = {}  # code → 발급 정보. 운영에서는 Redis/DB 에 둔다(1회용·만료 관리)



def hash_pw(pw: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000).hex()


# 시연용 계정(비밀번호는 DEMO_PASSWORD, 기본 demo1234). 계정 원장은 인가 서버만 가진다 — 리소스 서버는 토큰만 믿는다.
USERS = {
    "kim.pb": {"name": "김모란", "role": "pb", "dept": "강남PB센터"},
    "lee.analyst": {"name": "이오리", "role": "analyst", "dept": "리서치센터"},
    "park.comp": {"name": "박미금", "role": "compliance", "dept": "준법감시팀"},
}


def _credential(pw: str) -> tuple[bytes, str]:
    salt = secrets.token_bytes(16)          # 계정마다 다른 솔트 — 같은 비밀번호라도 해시가 다르다
    return salt, hash_pw(pw, salt)


CREDENTIALS = {u: _credential(settings.demo_password) for u in USERS}
_DUMMY = _credential(secrets.token_hex(8))  # 없는 아이디도 같은 시간 동안 해시해 아이디 존재 여부가 응답 시간으로 새지 않게


def authenticate(username: str, password: str) -> dict | None:
    salt, want = CREDENTIALS.get(username, _DUMMY)
    if hmac.compare_digest(want, hash_pw(password, salt)) and username in USERS:
        return {"username": username, **USERS[username]}
    return None


# ---------------------------------------------------------------- 로그인 보호
FAILS: dict[str, dict] = {}                 # 아이디 → {"n": 연속 실패, "until": 잠금 해제 시각}. 운영에서는 Redis 처럼 공유 저장소에
_FAIL_LOCK = threading.Lock()


def locked_for(username: str) -> int:
    """잠겨 있으면 남은 초, 아니면 0."""
    rec = FAILS.get(username)
    return max(0, int(rec["until"] - time.time()) + 1) if rec and rec.get("until", 0) > time.time() else 0


def record_failure(username: str) -> int:
    """실패를 세고, 한도에 닿으면 잠근다. 잠금 초를 돌려준다(아니면 0)."""
    with _FAIL_LOCK:
        rec = FAILS.setdefault(username, {"n": 0, "until": 0.0})
        rec["n"] += 1
        if rec["n"] >= settings.login_max_fails:
            rec["n"], rec["until"] = 0, time.time() + settings.login_lock_sec
            return settings.login_lock_sec
    return 0


def oauth_error(error: str, desc: str, status: int = 400, headers: dict | None = None):
    raise HTTPException(status, {"error": error, "error_description": desc}, headers=headers)


@app.get("/.well-known/oauth-authorization-server")
def metadata() -> dict:
    """RFC 8414 인가 서버 메타데이터: 클라이언트가 엔드포인트를 자동으로 찾는다."""
    return {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
            "jwks_uri": f"{ISSUER}/jwks.json", "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"], "code_challenge_methods_supported": ["S256"]}


@app.post("/authorize")
def authorize(response_type: str = Form(), client_id: str = Form(), redirect_uri: str = Form(),
              code_challenge: str = Form(), state: str = Form(), username: str = Form(), password: str = Form(),
              code_challenge_method: str = Form("S256"), scope: str = Form(""),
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
    wait = locked_for(username)
    if wait:                                  # 잠긴 동안은 비밀번호를 확인하지도 않는다
        authlog.record("login_locked", username)
        oauth_error("access_denied", f"로그인 실패가 반복돼 잠겼습니다. {(wait + 59) // 60}분 뒤에 다시 시도하세요", 429, {"Retry-After": str(wait)})
    user = authenticate(username, password)
    if not user:
        lock = record_failure(username)
        authlog.record("login_failed", username, locked=bool(lock))
        if lock:
            oauth_error("access_denied", f"로그인 {settings.login_max_fails}회 실패로 {lock // 60}분간 잠겼습니다", 429, {"Retry-After": str(lock)})
        oauth_error("access_denied", "아이디 또는 비밀번호가 올바르지 않습니다", 401)
    FAILS.pop(username, None)
    allowed = ROLE_SCOPES[user["role"]] & client["scopes"]
    requested = set(scope.split()) or (allowed - STEP_UP)   # scope 를 비우면 역할별 기본 로그인 scope(권한 상승 scope 제외)
    if not requested <= allowed:
        oauth_error("invalid_scope", f"허용되지 않은 scope 요청: {' '.join(sorted(requested - allowed))}")
    stepped = sorted(requested & STEP_UP)
    authlog.record("step_up" if stepped else "login", username, **({"scope": " ".join(stepped)} if stepped else {}))
    code = secrets.token_urlsafe(24)
    CODES[code] = {"client_id": client_id, "redirect_uri": redirect_uri, "challenge": code_challenge,
                   "scope": " ".join(sorted(requested)), "user": user, "exp": time.time() + CODE_TTL}
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=302)


def issue_token(user: dict, client_id: str, scope: str, resource: str = RESOURCE, ttl: int = TOKEN_TTL) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": user["username"], "name": user["name"], "role": user["role"],
              "dept": user["dept"], "client_id": client_id, "scope": scope, "aud": resource,
              "iat": now, "exp": now + ttl, "jti": secrets.token_hex(8)}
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
    ttl = STEPUP_TTL if set(info["scope"].split()) & STEP_UP else TOKEN_TTL   # 권한 상승 토큰은 짧게
    access = issue_token(info["user"], client_id, info["scope"], ttl=ttl)
    return {"access_token": access, "token_type": "Bearer", "expires_in": ttl, "scope": info["scope"]}


@app.get("/jwks.json")
def jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(PUBLIC_KEY, as_dict=True) | {"kid": KID, "use": "sig", "alg": "RS256"}
    return {"keys": [jwk]}


BUILD = code_hash()  # 기동 시점의 코드 해시 — 요청 때마다 다시 계산하면 옛 프로세스도 새 해시를 보고해 좀비 판별이 무력해진다


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "issuer": ISSUER, "build": BUILD}
