import os
import tempfile

# 테스트는 항상 모의 LLM·메모리 저장소로 — .env 에 키·주소가 있어도 실제 모델이나 운영 DB·Redis 를 건드리지 않는다
# (결과가 결정적이어야 하고, 테스트 대화가 운영 감사 원장에 섞이면 안 된다). 실제 DB·Redis 검증은 test_storage.py 의
# TEST_DATABASE_URL · TEST_REDIS_URL 로 따로 한다. load_dotenv 는 이미 있는 환경 변수를 덮지 않으므로 app 을 import 하기 전에 고정한다.
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "REDIS_URL", "DATABASE_URL"):
    os.environ[_k] = ""
os.environ["STATE_DIR"] = tempfile.mkdtemp(prefix="auth-test-")  # 로그인 감사 기록을 저장소 data/state 에 남기지 않게

import pytest
from fastapi.testclient import TestClient
from jwt import PyJWK
import jwt as pyjwt

from app.aserver import KID, PUBLIC_KEY, USERS, issue_token
from app.auth import inject_test_keys
from app.index import KnowledgeIndex
from app.main import _hits, app
from app.memory import ConversationStore
from app.rag import RagService


@pytest.fixture(scope="session", autouse=True)
def jwks_keys():
    """리소스 서버 검증기에 인가 서버의 공개키를 심는다(공개키는 공개값이라 민감 정보가 아니다)."""
    jwk = pyjwt.algorithms.RSAAlgorithm.to_jwk(PUBLIC_KEY, as_dict=True) | {"kid": KID, "use": "sig", "alg": "RS256"}
    inject_test_keys({KID: PyJWK.from_dict(jwk)})


@pytest.fixture(scope="session")
def index():
    return KnowledgeIndex().build()


@pytest.fixture()
def service(index):
    return RagService(index, store=ConversationStore(redis_url="", database_url=""))


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def mint(username: str, scope: str = "research:read") -> str:
    """인가 서버의 서명키로 토큰을 직접 발급한다(플로우 테스트는 test_oauth.py 에서 별도로 한다)."""
    rec = USERS[username]
    user = {"username": username, "name": rec["name"], "role": rec["role"], "dept": rec["dept"]}
    return issue_token(user, "stockpick-ui", scope)


@pytest.fixture()
def login(client):
    _hits.clear()

    def _login(username="kim.pb", scope=None):
        default = {"kim.pb": "research:read", "lee.analyst": "research:read draft:read",
                   "park.comp": "research:read draft:read audit:read"}
        token = mint(username, scope or default.get(username, "research:read"))
        return {"Authorization": f"Bearer {token}"}
    return _login
