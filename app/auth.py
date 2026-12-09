"""인증·인가: 비밀번호 해시, JWT 발급·검증, 역할 주입. (Day007 의존성 주입, Day009 토큰 인증, Day022 인증 실패 테스트)

RAG 프로젝트 단계에서는 사내 계정 로그인 + JWT(HS256) 로 단순화했다.
최종 프로젝트(stockpick)에서 OAuth 2.1 + PKCE, MCP 인가(Day011~017)로 확장한다.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings

ISSUER = "stockpick-rag"
AUDIENCE = "stockpick-rag-api"
_SALT = b"stockpick-demo-salt"


def hash_pw(pw: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), _SALT, 100_000).hex()


@dataclass(frozen=True)
class User:
    username: str
    name: str
    role: str
    dept: str


# 시연용 계정 (비밀번호는 모두 demo1234). 실제 서비스는 사내 SSO/OIDC 로 대체한다.
USERS = {
    "kim.pb": (User("kim.pb", "김모란", "pb", "강남PB센터"), hash_pw("demo1234")),
    "lee.analyst": (User("lee.analyst", "이오리", "analyst", "리서치센터"), hash_pw("demo1234")),
    "park.comp": (User("park.comp", "박미금", "compliance", "준법감시팀"), hash_pw("demo1234")),
}
ROLE_LABEL = {"pb": "PB(자산관리)", "analyst": "리서치 애널리스트", "compliance": "준법감시"}


def authenticate(username: str, password: str) -> User | None:
    rec = USERS.get(username)
    if rec and hmac.compare_digest(rec[1], hash_pw(password)):
        return rec[0]
    return None


def create_token(user: User, minutes: int | None = None) -> str:
    now = int(time.time())
    payload = {"sub": user.username, "role": user.role, "name": user.name, "iss": ISSUER, "aud": AUDIENCE,
               "iat": now, "exp": now + 60 * (minutes or settings.jwt_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


bearer = HTTPBearer(auto_error=False)


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    def fail(msg: str):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, msg, headers={"WWW-Authenticate": "Bearer"})

    if cred is None:
        fail("로그인이 필요합니다")
    try:
        data = jwt.decode(cred.credentials, settings.jwt_secret, algorithms=["HS256"],
                          audience=AUDIENCE, issuer=ISSUER)
    except jwt.ExpiredSignatureError:
        fail("토큰이 만료되었습니다")
    except jwt.InvalidAudienceError:
        fail("이 API 용 토큰이 아닙니다")
    except jwt.InvalidTokenError:
        fail("유효하지 않은 토큰입니다")
    rec = USERS.get(data["sub"])
    if not rec or rec[0].role != data.get("role"):
        fail("계정 정보가 바뀌었습니다. 다시 로그인하세요")
    return rec[0]
